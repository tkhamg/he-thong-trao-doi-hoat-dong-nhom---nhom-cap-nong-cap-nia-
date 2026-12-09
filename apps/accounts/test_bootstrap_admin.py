import os
from unittest.mock import patch

from django.contrib.auth.hashers import check_password
from django.core.management import call_command, CommandError
from django.test import TestCase

from core.models import TaiKhoan


class BootstrapAdminCommandTests(TestCase):
    def test_creates_admin_and_does_not_reset_it_on_subsequent_deploys(self):
        initial_environment = {
            "BOOTSTRAP_ADMIN_NAME": "System Admin",
            "BOOTSTRAP_ADMIN_EMAIL": "bootstrap-admin@ued.udn.vn",
            "BOOTSTRAP_ADMIN_PASSWORD": "A-Long-Unique-Admin-Pass-2026",
        }
        with patch.dict(os.environ, initial_environment, clear=False):
            call_command("bootstrap_admin")

        admin = TaiKhoan.objects.get(email="bootstrap-admin@ued.udn.vn")
        self.assertEqual(admin.vaiTro, "quan_tri_vien")
        self.assertFalse(admin.biKhoa)
        self.assertTrue(
            check_password(initial_environment["BOOTSTRAP_ADMIN_PASSWORD"], admin.matKhauBam)
        )

        changed_environment = {
            **initial_environment,
            "BOOTSTRAP_ADMIN_PASSWORD": "Another-Admin-Password-2026",
        }
        with patch.dict(os.environ, changed_environment, clear=False):
            call_command("bootstrap_admin")

        admin.refresh_from_db()
        self.assertTrue(
            check_password(initial_environment["BOOTSTRAP_ADMIN_PASSWORD"], admin.matKhauBam)
        )
        self.assertFalse(
            check_password(changed_environment["BOOTSTRAP_ADMIN_PASSWORD"], admin.matKhauBam)
        )

    def test_rejects_an_existing_non_admin_email(self):
        TaiKhoan.objects.create(
            hoTen="Existing Student",
            email="existing-user@ued.udn.vn",
            matKhauBam="unused",
            vaiTro="sinh_vien",
        )
        environment = {
            "BOOTSTRAP_ADMIN_NAME": "System Admin",
            "BOOTSTRAP_ADMIN_EMAIL": "existing-user@ued.udn.vn",
            "BOOTSTRAP_ADMIN_PASSWORD": "A-Long-Unique-Admin-Pass-2026",
        }

        with patch.dict(os.environ, environment, clear=False):
            with self.assertRaises(CommandError):
                call_command("bootstrap_admin")

        self.assertEqual(TaiKhoan.objects.get(email="existing-user@ued.udn.vn").vaiTro, "sinh_vien")

    def test_existing_admin_password_changes_only_with_explicit_flag(self):
        admin = TaiKhoan.objects.create(
            hoTen="System Admin",
            email="existing-admin@ued.udn.vn",
            matKhauBam="old-hash",
            vaiTro="quan_tri_vien",
        )
        environment = {
            "BOOTSTRAP_ADMIN_NAME": "System Admin",
            "BOOTSTRAP_ADMIN_EMAIL": "existing-admin@ued.udn.vn",
            "BOOTSTRAP_ADMIN_PASSWORD": "A-New-Unique-Admin-Pass-2026",
            "BOOTSTRAP_ADMIN_RESET_EXISTING": "true",
        }

        with patch.dict(os.environ, environment, clear=False):
            call_command("bootstrap_admin")

        admin.refresh_from_db()
        self.assertTrue(
            check_password(environment["BOOTSTRAP_ADMIN_PASSWORD"], admin.matKhauBam)
        )

    def test_rejects_simple_passwords(self):
        environment = {
            "BOOTSTRAP_ADMIN_NAME": "System Admin",
            "BOOTSTRAP_ADMIN_EMAIL": "weak-password-admin@ued.udn.vn",
            "BOOTSTRAP_ADMIN_PASSWORD": "admin",
        }

        with patch.dict(os.environ, environment, clear=False):
            with self.assertRaises(CommandError):
                call_command("bootstrap_admin")

        self.assertFalse(
            TaiKhoan.objects.filter(email="weak-password-admin@ued.udn.vn").exists()
        )
