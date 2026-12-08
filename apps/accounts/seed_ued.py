import os
import sys
import django

# Thiết lập môi trường Django để chạy độc lập từ Terminal
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'he_thong_trao_doi_hoat_dong_nhom.settings')
django.setup()

from core.models import Khoa, NganhHoc, LopSinhVien, BoMon


def nap_danh_muc_ued():
    # Cấu trúc: { "Tên Khoa": { "Tên Ngành": ["Danh sách lớp sinh hoạt"] } }
    # Đủ 8 Khoa; Khoa Toán - Tin có đủ 5 ngành + lớp sinh hoạt; 7 Khoa còn lại mỗi khoa 1 ngành tượng trưng.
    danh_muc = {
        "Khoa Toán - Tin": {
            "Sư phạm Toán học": ["23ST1", "24ST1", "25ST1", "26ST1"],
            "Sư phạm Tin học": ["23SPT", "24SPT", "25SPT", "26SPT"],
            "Công nghệ giáo dục": ["23CNGD", "24CNGD", "25CNGD", "26CNGD"],
            "Công nghệ thông tin": ["23CNTT1", "23CNTT2", "23CNTT3", "24CNTT1", "24CNTT2", "24CNTT3", "25CNTT1", "26CNTT1"],
            "Khoa học dữ liệu": ["22KHDL", "23KHDL", "24KHDL"],
        },
        "Khoa Vật lý - Hóa học": {
            "Sư phạm Vật lý": ["24SVL"],
        },
        "Khoa Sinh - Môi trường": {
            "Sư phạm Sinh học": ["24SS"],
        },
        "Khoa Ngữ văn - Truyền thông": {
            "Sư phạm Ngữ văn": ["24SNV"],
        },
        "Khoa Lịch sử - Địa lý - Chính trị": {
            "Sư phạm Lịch sử": ["24SLD" ],
        },
        "Khoa Tâm lý - Giáo dục - Công tác xã hội": {
            "Tâm lý học": ["24CTXH"],
        },
        "Khoa Giáo dục Tiểu học - Mầm non": {
            "Giáo dục Tiểu học": ["24GDTH", "24GDMN"],
        },
        "Khoa Giáo dục Nghệ thuật và Thể chất": {
            "Giáo dục Thể chất": ["24GDTC"],
        },
    }

    ds_bo_mon_mac_dinh = ["Bộ môn A", "Bộ môn B", "Bộ môn C"]
    so_khoa, so_nganh, so_lop, so_bomon = 0, 0, 0, 0

    for ten_khoa, ds_nganh in danh_muc.items():
        khoa_obj, created_k = Khoa.objects.get_or_create(tenKhoa=ten_khoa)
        if created_k:
            so_khoa += 1

        # Nạp 3 Bộ môn A, Bộ môn B, Bộ môn C cho từng Khoa
        for ten_bm in ds_bo_mon_mac_dinh:
            _, created_bm = BoMon.objects.get_or_create(
                maKhoa=khoa_obj,
                tenBoMon=ten_bm
            )
            if created_bm:
                so_bomon += 1

        for ten_nganh, ds_lop in ds_nganh.items():
            nganh_obj, created_n = NganhHoc.objects.get_or_create(
                maKhoa=khoa_obj,
                tenNganh=ten_nganh
            )
            if created_n:
                so_nganh += 1

            for ten_lop in ds_lop:
                _, created_l = LopSinhVien.objects.get_or_create(
                    tenLop=ten_lop.strip().upper(),
                    defaults={'maNganh': nganh_obj}
                )
                if created_l:
                    so_lop += 1

    print(f"Hoàn tất nạp danh mục UED: +{so_khoa} Khoa, +{so_nganh} Ngành, +{so_lop} Lớp sinh hoạt, +{so_bomon} Bộ môn.")
    print(f"Tổng hiện tại trong CSDL: {Khoa.objects.count()} Khoa | {NganhHoc.objects.count()} Ngành | {LopSinhVien.objects.count()} Lớp | {BoMon.objects.count()} Bộ môn.")


if __name__ == '__main__':
    nap_danh_muc_ued()