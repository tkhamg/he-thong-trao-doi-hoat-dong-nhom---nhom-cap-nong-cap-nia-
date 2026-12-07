from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Avg, Max
from django.utils import timezone
from django.contrib import messages
from core.models import (
    NhomHocTap, BangCongViec, CotCongViec, NhiemVu,
    PhanCongNhiemVu, ThanhVienNhom, TaiKhoan, LichSuNhiemVu
)


def _lay_nguoi_thao_tac(request):
    """Lấy tài khoản đang đăng nhập hoặc tài khoản mẫu đầu tiên khi chạy thử cục bộ."""
    if hasattr(request, 'current_user') and request.current_user:
        return request.current_user
    return TaiKhoan.objects.first()


def kanban_board(request, ma_nhom):
    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    bang, _ = BangCongViec.objects.get_or_create(
        maNhom=nhom, defaults={'tenBang': f'Bảng công việc - {nhom.tenNhom}'}
    )
    cac_cot = CotCongViec.objects.filter(maBang=bang).order_by('thuTu')
    tat_ca_nv = (
        NhiemVu.objects.filter(maBang=bang)
        .prefetch_related('phancongnhiemvu_set__maSinhVien__maTaiKhoan', 'lichsunhiemvu_set__nguoiThucHien')
        .order_by('-ngayTao')
    )

    avg_tiendo = tat_ca_nv.aggregate(tb=Avg('tienDo'))['tb'] or 0
    phan_tram_chung = round(avg_tiendo, 1)

    now = timezone.now()
    so_tre_han = tat_ca_nv.filter(hanHoanThanh__lt=now, tienDo__lt=100).count()

    du_lieu_cot = []
    for cot in cac_cot:
        nv_trong_cot = [nv for nv in tat_ca_nv if nv.maCot_id == cot.maCot]
        du_lieu_cot.append({'cot': cot, 'nhiem_vu': nv_trong_cot})

    thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom).select_related('maSinhVien__maTaiKhoan')

    context = {
        'nhom': nhom,
        'bang': bang,
        'cac_cot': cac_cot,
        'du_lieu_cot': du_lieu_cot,
        'phan_tram_chung': phan_tram_chung,
        'so_tre_han': so_tre_han,
        'thanh_vien': thanh_vien,
        'now': now,
    }
    return render(request, 'kanban/board.html', context)


def tao_cot(request, ma_nhom):
    """MOD-04-02: Tạo cột công việc mới trên bảng Kanban."""
    if request.method == 'POST':
        nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
        bang = get_object_or_404(BangCongViec, maNhom=nhom)
        ten_cot = request.POST.get('ten_cot', '').strip()
        if ten_cot:
            max_thu_tu = CotCongViec.objects.filter(maBang=bang).aggregate(m=Max('thuTu'))['m'] or 0
            CotCongViec.objects.create(maBang=bang, tenCot=ten_cot, thuTu=max_thu_tu + 1)
            messages.success(request, f"Đã thêm cột '{ten_cot}'.")
    return redirect('kanban:board', ma_nhom=ma_nhom)


def doi_ten_cot(request, ma_nhom, ma_cot):
    """MOD-04-03: Đổi tên cột công việc."""
    if request.method == 'POST':
        cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang__maNhom_id=ma_nhom)
        ten_moi = request.POST.get('ten_cot', '').strip()
        if ten_moi:
            cot.tenCot = ten_moi
            cot.save()
            messages.success(request, "Đã cập nhật tên cột.")
    return redirect('kanban:board', ma_nhom=ma_nhom)


def tao_nhiem_vu(request, ma_nhom):
    """MOD-04-05 & MOD-04-07: Tạo thẻ nhiệm vụ mới và phân công thành viên."""
    if request.method == 'POST':
        nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
        bang = get_object_or_404(BangCongViec, maNhom=nhom)
        cot_dau = CotCongViec.objects.filter(maBang=bang).order_by('thuTu').first()
        nguoi_tao = _lay_nguoi_thao_tac(request)

        tieu_de = request.POST.get('tieu_de', '').strip()
        mo_ta = request.POST.get('mo_ta', '').strip()
        han = request.POST.get('han_hoan_thanh') or None
        ma_sv_list = request.POST.getlist('nguoi_thuc_hien')

        if tieu_de:
            nv = NhiemVu.objects.create(
                maNhom=nhom, maBang=bang, maCot=cot_dau,
                tieuDe=tieu_de, moTa=mo_ta, nguoiTao=nguoi_tao, hanHoanThanh=han
            )
            for ma_sv in ma_sv_list:
                PhanCongNhiemVu.objects.create(
                    maNhiemVu=nv, maNhom=nhom, maSinhVien_id=ma_sv, nguoiPhanCong=nguoi_tao
                )
            LichSuNhiemVu.objects.create(
                maNhiemVu=nv, nguoiThucHien=nguoi_tao,
                duLieuMoi={'hanh_dong': 'Tạo nhiệm vụ mới', 'tieuDe': tieu_de, 'cot': cot_dau.tenCot}
            )
            messages.success(request, f"Đã thêm nhiệm vụ '{tieu_de}'.")
    return redirect('kanban:board', ma_nhom=ma_nhom)


def cap_nhat_nhiem_vu(request, ma_nhom, ma_nv):
    """MOD-04-06, MOD-04-07, MOD-04-08, MOD-04-09, MOD-04-10: Cập nhật cột, tiến độ, xác nhận và phân công."""
    if request.method == 'POST':
        nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom_id=ma_nhom)
        nguoi_sua = _lay_nguoi_thao_tac(request)

        du_lieu_cu = {
            'cot': nv.maCot.tenCot,
            'tienDo': nv.tienDo,
            'daXacNhan': getattr(nv, 'daXacNhanHoanThanh', False),
        }

        # 1. Cập nhật cột trạng thái (MOD-04-06)
        ma_cot_moi = request.POST.get('ma_cot')
        if ma_cot_moi:
            cot_moi = get_object_or_404(CotCongViec, maCot=ma_cot_moi, maBang=nv.maBang)
            nv.maCot = cot_moi
            # Tự động đặt tiến độ 100% nếu chuyển sang cột cuối cùng
            cot_cuoi = CotCongViec.objects.filter(maBang=nv.maBang).order_by('-thuTu').first()
            if cot_cuoi and cot_moi.maCot == cot_cuoi.maCot:
                nv.tienDo = 100

        # 2. Cập nhật phần trăm tiến độ thủ công (MOD-04-09)
        tien_do_moi = request.POST.get('tien_do')
        if tien_do_moi is not None and tien_do_moi != '':
            nv.tienDo = max(0, min(100, int(tien_do_moi)))

        # 3. Xác nhận hoàn thành bởi nhóm trưởng (MOD-04-10)
        if hasattr(nv, 'daXacNhanHoanThanh'):
            nv.daXacNhanHoanThanh = (request.POST.get('da_xac_nhan') == 'on')
            if nv.daXacNhanHoanThanh:
                nv.tienDo = 100

        nv.save()

        # 4. Cập nhật danh sách thành viên được gán (MOD-04-07 & MOD-04-08)
        if 'cap_nhat_phan_cong' in request.POST:
            ma_sv_chon = set(request.POST.getlist('nguoi_thuc_hien'))
            PhanCongNhiemVu.objects.filter(maNhiemVu=nv).exclude(maSinhVien_id__in=ma_sv_chon).delete()
            hien_tai = set(
                str(x) for x in PhanCongNhiemVu.objects.filter(maNhiemVu=nv).values_list('maSinhVien_id', flat=True)
            )
            for ma_sv in ma_sv_chon - hien_tai:
                PhanCongNhiemVu.objects.create(
                    maNhiemVu=nv, maNhom=nv.maNhom, maSinhVien_id=ma_sv, nguoiPhanCong=nguoi_sua
                )

        du_lieu_moi = {
            'cot': nv.maCot.tenCot,
            'tienDo': nv.tienDo,
            'daXacNhan': getattr(nv, 'daXacNhanHoanThanh', False),
        }
        if du_lieu_cu != du_lieu_moi or 'cap_nhat_phan_cong' in request.POST:
            LichSuNhiemVu.objects.create(
                maNhiemVu=nv, nguoiThucHien=nguoi_sua,
                duLieuCu=du_lieu_cu, duLieuMoi=du_lieu_moi
            )
        messages.success(request, f"Đã cập nhật nhiệm vụ '{nv.tieuDe}'.")
    return redirect('kanban:board', ma_nhom=ma_nhom)


def xoa_nhiem_vu(request, ma_nhom, ma_nv):
    """MOD-04-11: Xóa thẻ nhiệm vụ khỏi bảng."""
    if request.method == 'POST':
        nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom_id=ma_nhom)
        tieu_de = nv.tieuDe
        nv.delete()
        messages.warning(request, f"Đã xóa nhiệm vụ '{tieu_de}'.")
    return redirect('kanban:board', ma_nhom=ma_nhom)
def danh_sach_kanban(request):
    """MOD-04-01: Danh sách các nhóm học tập và bảng Kanban sinh viên đang tham gia."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').all()

    if nguoi_dung and hasattr(nguoi_dung, 'hososinhvien'):
        nhom_ids = ThanhVienNhom.objects.filter(
            maSinhVien=nguoi_dung.hososinhvien
        ).values_list('maNhom_id', flat=True)
        if nhom_ids:
            ds_nhom = ds_nhom.filter(maNhom__in=nhom_ids)

    now = timezone.now()
    ket_qua = []
    for nhom in ds_nhom:
        nv_qs = NhiemVu.objects.filter(maNhom=nhom)
        tong_nv = nv_qs.count()
        tien_do_tb = round(nv_qs.aggregate(tb=Avg('tienDo'))['tb'] or 0, 1)
        tre_han = nv_qs.filter(hanHoanThanh__lt=now, tienDo__lt=100).count()
        ket_qua.append({
            'nhom': nhom,
            'tong_nv': tong_nv,
            'tien_do_tb': tien_do_tb,
            'tre_han': tre_han,
        })

    return render(request, 'kanban/danh_sach.html', {'ket_qua': ket_qua})


def tien_do_nhom_giang_vien(request, ma_lop):
    """Màn hình 14: Giảng viên theo dõi tiến độ và cảnh báo trễ hạn của các nhóm trong lớp học phần."""
    ds_nhom = NhomHocTap.objects.filter(maLopHocPhan_id=ma_lop).select_related('maLopHocPhan')
    now = timezone.now()
    du_lieu_nhom = []
    for nhom in ds_nhom:
        nv_qs = NhiemVu.objects.filter(maNhom=nhom)
        tong_nv = nv_qs.count()
        hoan_thanh = nv_qs.filter(tienDo=100).count()
        tre_han = nv_qs.filter(hanHoanThanh__lt=now, tienDo__lt=100).count()
        tien_do_tb = round(nv_qs.aggregate(tb=Avg('tienDo'))['tb'] or 0, 1)
        du_lieu_nhom.append({
            'nhom': nhom,
            'tong_nv': tong_nv,
            'hoan_thanh': hoan_thanh,
            'tre_han': tre_han,
            'tien_do_tb': tien_do_tb,
        })

    return render(request, 'kanban/tien_do_lop.html', {
        'du_lieu_nhom': du_lieu_nhom,
        'ma_lop': ma_lop,
    }) 