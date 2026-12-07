from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.groups.models import StudyGroup  # đổi theo app thật

from .validators import MAX_UPLOAD_SIZE

User = get_user_model()


@override_settings(MEDIA_ROOT="/tmp/collab_media_test")
class CollaborationTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("a", password="x")
        self.b = User.objects.create_user("b", password="x")
        self.outsider = User.objects.create_user("o", password="x")
        self.g = StudyGroup.objects.create(name="G1")
        self.g.members.add(self.a, self.b)
        self.base = f"/collab/groups/{self.g.id}"

    def test_send_and_history(self):
        self.client.force_login(self.a)
        for i in range(35):
            r = self.client.post(f"{self.base}/messages/send/", {"content": f"m{i}"})
            self.assertEqual(r.status_code, 201)
        r = self.client.get(f"{self.base}/messages/").json()
        self.assertEqual(len(r["messages"]), 30)
        self.assertTrue(r["has_more"])
        self.assertEqual(r["messages"][-1]["content"], "m34")
        older = self.client.get(f"{self.base}/messages/?before={r['messages'][0]['id']}").json()
        self.assertEqual(len(older["messages"]), 5)
        self.assertFalse(older["has_more"])

    def test_empty_message_rejected(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(f"{self.base}/messages/send/", {"content": "   "}).status_code, 400)

    def test_non_member_forbidden_and_anonymous_redirected(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(f"{self.base}/messages/").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(f"{self.base}/messages/").status_code, 302)

    def test_upload_ok_and_download(self):
        self.client.force_login(self.a)
        f = SimpleUploadedFile("bao cao.pdf", b"%PDF-1.4 hello")
        r = self.client.post(f"{self.base}/documents/upload/", {"file": f})
        self.assertEqual(r.status_code, 201, r.content)
        doc = r.json()
        self.client.force_login(self.b)
        d = self.client.get(doc["download_url"])
        self.assertEqual(d.status_code, 200)
        self.assertEqual(b"".join(d.streaming_content), b"%PDF-1.4 hello")

    def test_upload_over_50mb_rejected(self):
        self.client.force_login(self.a)
        big = SimpleUploadedFile("big.pdf", b"0" * (MAX_UPLOAD_SIZE + 1))
        r = self.client.post(f"{self.base}/documents/upload/", {"file": big})
        self.assertEqual(r.status_code, 400)
        self.assertIn("file_too_large", r.content.decode())

    def test_upload_exactly_50mb_ok(self):
        self.client.force_login(self.a)
        f = SimpleUploadedFile("edge.pdf", b"0" * MAX_UPLOAD_SIZE)
        self.assertEqual(self.client.post(f"{self.base}/documents/upload/", {"file": f}).status_code, 201)

    def test_bad_extension_rejected(self):
        self.client.force_login(self.a)
        f = SimpleUploadedFile("virus.exe", b"x")
        r = self.client.post(f"{self.base}/documents/upload/", {"file": f})
        self.assertEqual(r.status_code, 400)
        self.assertIn("bad_extension", r.content.decode())

    def test_outsider_cannot_download(self):
        self.client.force_login(self.a)
        doc = self.client.post(f"{self.base}/documents/upload/", {"file": SimpleUploadedFile("a.txt", b"hi")}).json()
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(doc["download_url"]).status_code, 403)