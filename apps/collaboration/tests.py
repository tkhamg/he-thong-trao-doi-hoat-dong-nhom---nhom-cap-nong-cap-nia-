from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import TaiLieu, ThaoLuan

User = get_user_model()


class CollaborationModuleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="khangvt", password="password123")
        self.client.login(username="khangvt", password="password123")

    def test_trang_chu_khi_chua_co_nhom(self):
        res = self.client.get(reverse("collaboration:index"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Bạn chưa tham gia nhóm học tập nào.")

    def test_gui_va_xoa_thao_luan(self):
        url = reverse("collaboration:room", args=["NHOM_HOC_TAP", 1])
        res = self.client.post(url, {"action": "send_chat", "noi_dung": "Xin chào cả nhóm!"})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(ThaoLuan.objects.count(), 1)

        msg = ThaoLuan.objects.first()
        self.client.post(reverse("collaboration:xoa_thao_luan", args=[msg.pk]))
        self.assertEqual(ThaoLuan.objects.count(), 0)

    def test_dang_va_xoa_tai_lieu(self):
        url = reverse("collaboration:room", args=["NHOM_HOC_TAP", 1])
        res = self.client.post(url, {
            "action": "upload_doc",
            "tieu_de": "Slide báo cáo",
            "lien_ket": "https://drive.google.com/example",
        })
        self.assertEqual(res.status_code, 302)
        self.assertEqual(TaiLieu.objects.count(), 1)

        doc = TaiLieu.objects.first()
        self.client.post(reverse("collaboration:xoa_tai_lieu", args=[doc.pk]))
        self.assertEqual(TaiLieu.objects.count(), 0)
