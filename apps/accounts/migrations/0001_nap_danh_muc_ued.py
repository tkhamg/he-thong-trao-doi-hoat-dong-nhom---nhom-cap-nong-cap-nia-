from django.db import migrations
from django.contrib.auth.hashers import make_password
from apps.accounts.seed_ued import nap_danh_muc_ued


def tu_dong_nap_du_lieu_ued(apps, schema_editor):
    # 1. Nạp tự động 8 Khoa, 12 Ngành và 23 Lớp sinh hoạt
    nap_danh_muc_ued()

    # 2. Khởi tạo sẵn tài khoản Quản trị viên mặc định nếu chưa có
    TaiKhoan = apps.get_model('core', 'TaiKhoan')
    TaiKhoan.objects.get_or_create(
        email='admin@ued.udn.vn',
        defaults={
            'hoTen': 'Quản trị viên Hệ thống',
            'matKhauBam': make_password('AdminUED@2026!', hasher='argon2'),
            'vaiTro': 'quan_tri_vien',
            'biKhoa': False,
        }
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(tu_dong_nap_du_lieu_ued, migrations.RunPython.noop),
    ]