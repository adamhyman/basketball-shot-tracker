import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, Notification, User
from sync.models import next_version

from .models import AbuseReport, Friendship, Media, MediaTag

JPEG = b'\xff\xd8\xff\xe0' + b'\x00' * 100
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 100

MEDIA_ROOT = tempfile.mkdtemp()


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member, role):
    Link.objects.create(manager=manager, member=member, role=role, updated_at=timezone.now(), version=next_version())


def kinds(user):
    return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class GalleryTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.alex = User.objects.create_user('alex@example.com', None, first_name='Alex', is_player=True, username='alex')
        self.sam = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, username='sam')
        self.coach = User.objects.create_user('coach@example.com', None, first_name='Cam', is_coach=True)
        self.kid = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, username='kim')
        link(self.sam, self.kid, Link.Role.PARENT)
        link(self.coach, self.kid, Link.Role.COACH)

    def befriend(self, a, b):
        friendship_id = client_for(a).post('/api/friends/', {'userId': b.id}, format='json').data['id']
        client_for(b).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json')

    def upload(self, user, data=JPEG, name='photo.jpg', tags=(), expect=201, caption=''):
        file = SimpleUploadedFile(name, data)
        res = client_for(user).post(
            '/api/media/', {'file': file, 'caption': caption, 'tags': ','.join(str(t.id) for t in tags)}, format='multipart'
        )
        self.assertEqual(res.status_code, expect, res.data)
        return res.data


class FriendTests(GalleryTestCase):
    def test_ask_by_username_and_accept(self):
        res = client_for(self.alex).post('/api/friends/', {'username': 'SAM'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(kinds(self.sam), ['friend_request'])
        self.assertEqual(client_for(self.alex).get('/api/friends/').data['sent'][0]['to']['firstName'], 'Sam')
        # Only Sam can answer.
        self.assertEqual(client_for(self.alex).post(f'/api/friends/{res.data["id"]}/', {'answer': 'accept'}, format='json').status_code, 403)
        res = client_for(self.sam).post(f'/api/friends/{res.data["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual(res.data['status'], 'accepted')
        self.assertEqual(kinds(self.alex), ['friend_accepted'])
        self.assertEqual([f['firstName'] for f in client_for(self.alex).get('/api/friends/').data['friends']], ['Sam'])
        self.assertEqual(client_for(self.sam).get('/api/notifications/').data['unread'], 0)

    def test_one_request_either_way_and_not_yourself(self):
        client_for(self.alex).post('/api/friends/', {'userId': self.sam.id}, format='json')
        self.assertEqual(client_for(self.sam).post('/api/friends/', {'userId': self.alex.id}, format='json').status_code, 409)
        self.assertEqual(client_for(self.alex).post('/api/friends/', {'userId': self.alex.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.alex).post('/api/friends/', {'username': 'nobody'}, format='json').status_code, 404)

    def test_take_back_and_unfriend(self):
        friendship_id = client_for(self.alex).post('/api/friends/', {'userId': self.sam.id}, format='json').data['id']
        self.assertEqual(client_for(self.alex).delete(f'/api/friends/{friendship_id}/').data['status'], 'canceled')
        self.assertEqual(kinds(self.sam), [])
        self.befriend(self.alex, self.sam)
        friendship_id = Friendship.objects.get(status='accepted').id
        self.assertEqual(client_for(self.sam).delete(f'/api/friends/{friendship_id}/').data['status'], 'ended')
        self.assertEqual(client_for(self.alex).get('/api/friends/').data['friends'], [])

    def test_requests_to_a_youth_go_to_their_parent(self):
        friendship_id = client_for(self.alex).post('/api/friends/', {'userId': self.kid.id}, format='json').data['id']
        self.assertEqual(kinds(self.sam), ['friend_request'])
        self.assertEqual(client_for(self.kid).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json').status_code, 403)
        self.assertEqual(client_for(self.sam).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json').data['status'], 'accepted')

    def test_a_youths_requests_wait_for_their_parent(self):
        friendship_id = client_for(self.kid).post('/api/friends/', {'userId': self.alex.id}, format='json').data['id']
        self.assertEqual(kinds(self.sam), ['friend_approval'])
        self.assertEqual(kinds(self.alex), [])
        # The coach isn't a parent, so can't approve.
        self.assertEqual(client_for(self.coach).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json').status_code, 404)
        client_for(self.sam).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json')
        self.assertEqual(kinds(self.alex), ['friend_request'])
        client_for(self.alex).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json')
        # The youth's parents hear about it.
        self.assertIn('friend_accepted', kinds(self.sam))

    def test_youth_without_a_parent_cant_have_friend_requests(self):
        lone = User.objects.create_user(None, None, first_name='Lou', type=User.Type.YOUTH)
        self.assertEqual(client_for(self.alex).post('/api/friends/', {'userId': lone.id}, format='json').status_code, 400)
        self.assertEqual(client_for(lone).post('/api/friends/', {'userId': self.alex.id}, format='json').status_code, 400)

    def test_person_page_shows_the_friendship(self):
        self.alex.is_coach = True
        self.alex.save()
        page = client_for(self.sam).get('/api/people/coach/alex/').data
        self.assertIsNone(page['friendship'])
        client_for(self.sam).post('/api/friends/', {'userId': self.alex.id}, format='json')
        page = client_for(self.sam).get('/api/people/coach/alex/').data
        self.assertEqual((page['friendship']['status'], page['friendship']['sentByYou']), ('pending', True))


class MediaTests(GalleryTestCase):
    def test_upload_a_photo_and_anyone_can_see_it(self):
        media = self.upload(self.alex, caption='Game winner')
        self.assertEqual((media['kind'], media['caption']), ('photo', 'Game winner'))
        res = APIClient().get(media['fileUrl'])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(b''.join(res.streaming_content), JPEG)
        self.assertEqual(client_for(self.alex).get('/api/media/').data['uploads'][0]['id'], media['id'])

    def test_videos_and_bad_files(self):
        self.assertEqual(self.upload(self.alex, MP4, 'clip.mp4')['kind'], 'video')
        self.upload(self.alex, b'hello', 'notes.txt', expect=400)

    def test_who_you_can_tag(self):
        self.befriend(self.alex, self.sam)
        names = [p['name'] for p in client_for(self.coach).get('/api/media/taggable/').data]
        self.assertEqual(names, ['Cam', 'Kim'])
        names = [p['name'] for p in client_for(self.alex).get('/api/media/taggable/').data]
        self.assertEqual(names, ['Alex', 'Sam'])
        # Not friends, not their child, not someone they coach.
        self.upload(self.alex, tags=[self.coach], expect=400)
        self.assertEqual(Media.objects.count(), 0)

    def test_tagging_a_friend_asks_them(self):
        self.befriend(self.alex, self.sam)
        media = self.upload(self.alex, tags=[self.sam])
        self.assertEqual(media['tags'][0]['status'], 'pending')
        notes = client_for(self.sam).get('/api/notifications/').data
        tag = next(n for n in notes['notifications'] if n['kind'] == 'media_tag')['mediaTag']
        self.assertEqual(tag['media']['id'], media['id'])
        self.assertEqual(client_for(self.alex).post(f'/api/media-tags/{tag["id"]}/', {'answer': 'accept'}, format='json').status_code, 403)
        res = client_for(self.sam).post(f'/api/media-tags/{tag["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual(res.data['status'], 'accepted')
        self.assertEqual([m['id'] for m in client_for(self.sam).get('/api/media/').data['tagged']], [media['id']])

    def test_coach_tags_a_youth_and_the_parent_answers(self):
        media = self.upload(self.coach, tags=[self.kid])
        self.assertEqual(kinds(self.sam), ['media_tag'])
        self.assertEqual(kinds(self.kid), [])
        tag_id = media['tags'][0]['id']
        self.assertEqual(client_for(self.kid).post(f'/api/media-tags/{tag_id}/', {'answer': 'accept'}, format='json').status_code, 403)
        client_for(self.sam).post(f'/api/media-tags/{tag_id}/', {'answer': 'decline'}, format='json')
        self.assertEqual(MediaTag.objects.get().status, 'declined')
        self.assertEqual(client_for(self.sam).get('/api/media/').data['tagged'], [])

    def test_tagging_an_earlier_upload(self):
        self.befriend(self.alex, self.sam)
        media = self.upload(self.alex)
        res = client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.sam.id}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([(t['person']['firstName'], t['status']) for t in res.data['tags']], [('Sam', 'pending')])
        self.assertIn('media_tag', kinds(self.sam))
        # Not twice, not someone they can't tag, and only on their own uploads.
        self.assertEqual(client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.sam.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.coach.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.sam).post(f'/api/media/{media["id"]}/tags/', {'userId': self.sam.id}, format='json').status_code, 404)

    def test_parent_tagging_their_own_child_is_accepted_right_away(self):
        media = self.upload(self.sam, tags=[self.kid, self.sam])
        self.assertEqual([t['status'] for t in media['tags']], ['accepted', 'accepted'])
        self.assertEqual(Notification.objects.count(), 0)

    def test_youth_without_a_parent_cant_be_tagged(self):
        lone = User.objects.create_user(None, None, first_name='Lou', type=User.Type.YOUTH)
        link(self.coach, lone, Link.Role.COACH)
        res = self.upload(self.coach, tags=[lone], expect=400)
        self.assertIn('parent', res['error'])

    def test_deleting_hides_it_but_keeps_the_file(self):
        media = self.upload(self.alex)
        self.assertEqual(client_for(self.sam).delete(f'/api/media/{media["id"]}/').status_code, 404)
        self.assertEqual(client_for(self.alex).delete(f'/api/media/{media["id"]}/').status_code, 204)
        self.assertEqual(APIClient().get(media['fileUrl']).status_code, 404)
        self.assertEqual(client_for(self.alex).get('/api/media/').data['uploads'], [])
        saved = Media.objects.get()
        self.assertTrue(saved.deleted)
        self.assertTrue(saved.file.storage.exists(saved.file.name))
        # Its tags' notifications go away too.
        media = self.upload(self.coach, tags=[self.kid])
        client_for(self.coach).delete(f'/api/media/{media["id"]}/')
        self.assertEqual(client_for(self.sam).get('/api/notifications/').data, {'notifications': [], 'unread': 0})

    def test_reporting_hides_it_until_reviewed(self):
        self.befriend(self.alex, self.sam)
        media = self.upload(self.alex, tags=[self.sam])
        res = client_for(self.sam).post(f'/api/media/{media["id"]}/report/', {'reason': 'Not me'}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(APIClient().get(media['fileUrl']).status_code, 404)
        self.assertEqual(AbuseReport.objects.get().reason, 'Not me')
        self.assertIsNone(client_for(self.alex).get('/api/media/').data['uploads'][0]['fileUrl'])

    def test_admin_shows_reported_photos_again(self):
        media = self.upload(self.alex)
        client_for(self.sam).post(f'/api/media/{media["id"]}/report/', {}, format='json')
        admin = User.objects.create_superuser('admin@example.com', 'pw-12345678')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(f'/admin/gallery/media/{media["id"]}/change/').status_code, 200)
        report = AbuseReport.objects.get()
        self.client.post('/admin/gallery/abusereport/', {'action': 'show_again', '_selected_action': [report.id]})
        self.assertFalse(Media.objects.get().hidden)
