import os

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from core.models import TaiKhoan


class Command(BaseCommand):
    help = "Create the initial application administrator from environment variables."

    def handle(self, *args, **options):
        name = os.environ.get("BOOTSTRAP_ADMIN_NAME", "").strip()
        email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
        reset_existing_value = os.environ.get(
            "BOOTSTRAP_ADMIN_RESET_EXISTING", ""
        ).strip().lower()

        missing = [
            variable
            for variable, value in (
                ("BOOTSTRAP_ADMIN_NAME", name),
                ("BOOTSTRAP_ADMIN_EMAIL", email),
                ("BOOTSTRAP_ADMIN_PASSWORD", password),
            )
            if not value
        ]
        if missing:
            raise CommandError(
                "Set all bootstrap variables in the deployment environment: "
                + ", ".join(missing)
            )

        if reset_existing_value not in {"", "0", "1", "false", "true", "no", "yes"}:
            raise CommandError("BOOTSTRAP_ADMIN_RESET_EXISTING must be true or false.")
        reset_existing = reset_existing_value in {"1", "true", "yes"}

        if len(name) > 150 or len(email) > 254 or len(password) > 256:
            raise CommandError("Name, email, or password exceeds the allowed length.")

        try:
            validate_email(email)
        except ValidationError as error:
            raise CommandError("BOOTSTRAP_ADMIN_EMAIL must be a valid email address.") from error

        if not email.endswith("@ued.udn.vn"):
            raise CommandError("BOOTSTRAP_ADMIN_EMAIL must use the @ued.udn.vn domain.")

        if (
            len(password) < 12
            or not any(character.isalpha() for character in password)
            or not any(character.isdigit() for character in password)
        ):
            raise CommandError(
                "Bootstrap password must contain at least 12 characters, "
                "including a letter and a number."
            )

        try:
            validate_password(password, TaiKhoan(hoTen=name, email=email))
        except ValidationError as error:
            raise CommandError("; ".join(error.messages)) from error

        existing_account = TaiKhoan.objects.filter(email__iexact=email).first()
        if existing_account:
            if existing_account.vaiTro != "quan_tri_vien":
                raise CommandError("The bootstrap email already belongs to a non-admin account.")
            if existing_account.biKhoa:
                raise CommandError("The bootstrap admin account exists but is locked.")
            if reset_existing:
                if check_password(password, existing_account.matKhauBam):
                    self.stdout.write("Bootstrap admin password is already current.")
                    return
                existing_account.matKhauBam = make_password(password, hasher="argon2")
                existing_account.save(update_fields=["matKhauBam"])
                self.stdout.write(self.style.SUCCESS("Bootstrap admin password updated."))
                return
            self.stdout.write("Bootstrap admin already exists; no changes made.")
            return

        try:
            with transaction.atomic():
                TaiKhoan.objects.create(
                    hoTen=name,
                    email=email,
                    matKhauBam=make_password(password, hasher="argon2"),
                    vaiTro="quan_tri_vien",
                    biKhoa=False,
                )
        except IntegrityError as error:
            raise CommandError(
                "An account with the bootstrap email already exists; no changes made."
            ) from error

        self.stdout.write(self.style.SUCCESS("Bootstrap admin created."))
