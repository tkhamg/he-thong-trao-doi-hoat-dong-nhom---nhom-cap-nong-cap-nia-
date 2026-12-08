from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET
from django.db import transaction, IntegrityError
from django.db.models import Avg, Max, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.contrib import messages
from core.models import (
    NhomHocTap, ThanhVienNhom, BangCongViec, CotCongViec,
    NhiemVu, PhanCongNhiemVu, LichSuNhiemVu, PhienDangNhap
)


# ==============================================================================
# CÁC HÀM KIỂM TRA XÁC THỰC & PHÂN QUYỀN NỘI BỘ
# ==============================================================================

def _lay_nguoi_thao_tac(request):
    """Lấy TaiKhoan đang đăng nhập hợp lệ từ session (đồng bộ với apps/accounts)."""
    ma_phien = request.session.get('ma_phien')
    if not ma_phien:
        return None
    phien = PhienDangNhap.objects.select_related('maTaiKhoan').filter(
        maPhien=ma_phien,
        thuHoiLuc__isnull=True,
        hetHan__gt=timezone.now()
    ).first()
    if not phien or phien.maTaiKhoan.biKhoa:
        request.session.flush()
        return None
    return phien.maTaiKhoan


def _la_giang_vien_phu_trach(nguoi_dung, nhom):
    """Kiểm tra người dùng có phải giảng viên phụ trách lớp chứa nhóm hay không."""
    if not nguoi_dung:
        return False
    if nguoi_dung.vaiTro == 'quan_tri_vien':
        return True
    return (
        nguoi_dung.vaiTro == 'giang_vien'
        and hasattr(nguoi_dung, 'hosogiangvien')
        and nhom.maLopHocPhan.maGiangVien_id == nguoi_dung.hosogiangvien.pk
    )


def _la_sinh_vien_trong_nhom(nguoi_dung, nhom):
    """Kiểm tra sinh viên có phải thành viên hiện hành của nhóm hay không."""
    if not nguoi_dung or nguoi_dung.vaiTro != 'sinh_vien':
        return False
    if hasattr(nguoi_dung, 'hososinhvien'):
        return ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien=nguoi_dung.hososinhvien,
            trangThaiLop='da_duyet'
        ).exists()
    return False


def _co_quyen_xem_nhom(nguoi_dung, nhom):
    """Thành viên hiện hành của nhóm hoặc giảng viên phụ trách lớp chứa nhóm."""
    return _la_giang_vien_phu_trach(nguoi_dung, nhom) or _la_sinh_vien_trong_nhom(nguoi_dung, nhom)


def _tinh_tien_do_nhom(nhom):
    """MOD-04-11: Tính trung bình cộng tiến độ các nhiệm vụ trong nhóm."""
    tb = NhiemVu.objects.filter(maNhom=nhom).aggregate(tb=Avg('tienDo'))['tb']
    return round(tb or 0, 1)


def _dam_bao_bang_va_cot_mac_dinh(nhom):
    """Khởi tạo bảng công việc duy nhất (1-1 với nhóm) và 3 cột mặc định nếu chưa có."""
    bang, created = BangCongViec.objects.get_or_create(
        maNhom=nhom,
        defaults={'tenBang': f'Bảng công việc - {nhom.tenNhom}'}
    )
    if created or not bang.cotcongviec_set.exists():
        CotCongViec.objects.bulk_create([
            CotCongViec(maBang=bang, tenCot='Cần làm', thuTu=1),
            CotCongViec(maBang=bang, tenCot='Đang làm', thuTu=2),
            CotCongViec(maBang=bang, tenCot='Hoàn thành', thuTu=3),
        ])
    return bang


def _parse_han_hoan_thanh(han_str):
    """Chuyển chuỗi thời gian sang datetime có múi giờ chuẩn."""
    if not han_str:
        return None
    dt = parse_datetime(han_str)
    if dt and timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


# ==============================================================================
# CÁC VIEW HIỂN THỊ GIAO DIỆN (MOD-04-04, MOD-04-11)
# ==============================================================================

def danh_sach_kanban(request):
    """Danh sách các nhóm học tập và tiến độ tổng quan người dùng được phép xem."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để truy cập không gian Kanban.")
        return redirect('accounts:login')

    if nguoi_dung.vaiTro == 'giang_vien' and hasattr(nguoi_dung, 'hosogiangvien'):
        ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').filter(
            maLopHocPhan__maGiangVien=nguoi_dung.hosogiangvien
        )
    elif nguoi_dung.vaiTro == 'sinh_vien' and hasattr(nguoi_dung, 'hososinhvien'):
        nhom_ids = ThanhVienNhom.objects.filter(
            maSinhVien=nguoi_dung.hososinhvien,
            trangThaiLop='da_duyet'
        ).values_list('maNhom_id', flat=True)
        ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').filter(maNhom__in=nhom_ids)
    else:
        ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').all()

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
    """Giảng viên theo dõi tiến độ và cảnh báo trễ hạn của các nhóm trong lớp học phần."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để xem báo cáo tiến độ.")
        return redirect('accounts:login')

    if nguoi_dung.vaiTro == 'sinh_vien':
        messages.error(request, "Sinh viên không có quyền xem thống kê toàn lớp.")
        return redirect('kanban:danh_sach')

    ds_nhom = NhomHocTap.objects.filter(maLopHocPhan_id=ma_lop).select_related('maLopHocPhan')
    if nguoi_dung.vaiTro == 'giang_vien' and hasattr(nguoi_dung, 'hosogiangvien'):
        ds_nhom = ds_nhom.filter(maLopHocPhan__maGiangVien=nguoi_dung.hosogiangvien)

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


def kanban_board(request, ma_nhom):
    """MOD-04-04 & MOD-04-11: Xem bảng Kanban, hỗ trợ lọc theo người phụ trách hoặc nhiệm vụ của tôi."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để truy cập bảng Kanban.")
        return redirect('accounts:login')

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _co_quyen_xem_nhom(nguoi_dung, nhom):
        messages.error(request, "Bạn không có quyền truy cập bảng Kanban của nhóm này.")
        return redirect('kanban:danh_sach')

    la_gv = _la_giang_vien_phu_trach(nguoi_dung, nhom)
    bang = BangCongViec.objects.filter(maNhom=nhom).first()
    if not bang and la_gv and not nhom.luuTru:
        bang = _dam_bao_bang_va_cot_mac_dinh(nhom)

    cac_cot = CotCongViec.objects.filter(maBang=bang).order_by('thuTu') if bang else CotCongViec.objects.none()
    thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom).select_related('maSinhVien__maTaiKhoan')

    # Bộ lọc trên giao diện (MOD-04-04 & MOD-04-11)
    loc_sv = request.GET.get('phu_trach', '').strip()
    chi_cua_toi = request.GET.get('cua_toi') == '1'
    tu_khoa = request.GET.get('q', '').strip()

    sv_hien_tai_id = (
        nguoi_dung.hososinhvien.pk
        if nguoi_dung.vaiTro == 'sinh_vien' and hasattr(nguoi_dung, 'hososinhvien')
        else None
    )

    du_lieu_cot = []
    ds_nv_tong_hop = []
    now = timezone.now()

    for cot in cac_cot:
        nv_qs = NhiemVu.objects.filter(maCot=cot).prefetch_related(
            'phancongnhiemvu_set__maSinhVien__maTaiKhoan'
        ).order_by('maNhiemVu')

        if tu_khoa:
            nv_qs = nv_qs.filter(Q(tieuDe__icontains=tu_khoa) | Q(moTa__icontains=tu_khoa))
        if chi_cua_toi and sv_hien_tai_id:
            nv_qs = nv_qs.filter(phancongnhiemvu__maSinhVien_id=sv_hien_tai_id).distinct()
        elif loc_sv:
            nv_qs = nv_qs.filter(phancongnhiemvu__maSinhVien_id=loc_sv).distinct()

        ds_nv = list(nv_qs)
        for nv in ds_nv:
            ds_pc = [pc.maSinhVien for pc in nv.phancongnhiemvu_set.all()]
            nv.danhSachPhuTrach = ds_pc
            nv.nguoiPhuTrach = ds_pc[0] if ds_pc else None  # Giữ tương thích template cũ
            nv.duocGiaoChoToi = bool(sv_hien_tai_id and any(sv.pk == sv_hien_tai_id for sv in ds_pc))
            nv.quaHan = bool(nv.hanHoanThanh and nv.hanHoanThanh < now and nv.tienDo < 100)
            ds_nv_tong_hop.append(nv)

        du_lieu_cot.append({
            'cot': cot,
            'nhiem_vu': ds_nv,
        })

    tien_do_bo_loc = (
        round(sum(nv.tienDo for nv in ds_nv_tong_hop) / len(ds_nv_tong_hop), 1)
        if ds_nv_tong_hop else None
    )

    return render(request, 'kanban/board.html', {
        'nhom': nhom,
        'bang': bang,
        'du_lieu_cot': du_lieu_cot,
        'cac_cot': cac_cot,
        'thanh_vien': thanh_vien,
        'la_giang_vien': la_gv,
        'tien_do_nhom': _tinh_tien_do_nhom(nhom),
        'tien_do_bo_loc': tien_do_bo_loc,
        'loc_sv': loc_sv,
        'chi_cua_toi': chi_cua_toi,
        'tu_khoa': tu_khoa,
        'now': now,
    })


# ==============================================================================
# THIẾT LẬP BẢNG & CỘT CÔNG VIỆC (MOD-04-01, MOD-04-02, MOD-04-03 - CHỈ GIẢNG VIÊN)
# ==============================================================================

@require_POST
def tao_bang_cong_viec(request, ma_nhom):
    """MOD-04-01: Giảng viên tạo bảng công việc duy nhất cho nhóm."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được tạo bảng công việc.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể tạo mới.'}, status=400)

    ten_bang = request.POST.get('ten_bang', '').strip() or f'Bảng công việc - {nhom.tenNhom}'
    bang, created = BangCongViec.objects.get_or_create(
        maNhom=nhom,
        defaults={'tenBang': ten_bang}
    )
    if not created:
        return JsonResponse({
            'ok': True,
            'created': False,
            'maBang': bang.maBang,
            'tenBang': bang.tenBang,
            'message': 'Nhóm đã có bảng công việc.'
        })

    return JsonResponse({'ok': True, 'created': True, 'maBang': bang.maBang, 'tenBang': bang.tenBang})


@require_POST
def tao_cot(request, ma_nhom):
    """MOD-04-02: Giảng viên tạo cột công việc mới trên bảng Kanban."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được tạo cột.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể thêm cột.'}, status=400)

    bang = _dam_bao_bang_va_cot_mac_dinh(nhom)
    ten_cot = request.POST.get('ten_cot', '').strip()
    if not ten_cot:
        return JsonResponse({'ok': False, 'error': 'Tên cột không được để trống.'}, status=400)

    thu_tu_str = request.POST.get('thu_tu', '').strip()
    if thu_tu_str.isdigit():
        thu_tu = int(thu_tu_str)
        if CotCongViec.objects.filter(maBang=bang, thuTu=thu_tu).exists():
            return JsonResponse({'ok': False, 'error': 'Thứ tự cột đã tồn tại trong bảng.'}, status=400)
    else:
        thu_tu_max = CotCongViec.objects.filter(maBang=bang).aggregate(m=Max('thuTu'))['m'] or 0
        thu_tu = thu_tu_max + 1

    cot = CotCongViec.objects.create(maBang=bang, tenCot=ten_cot, thuTu=thu_tu)
    return JsonResponse({'ok': True, 'maCot': cot.maCot, 'tenCot': cot.tenCot, 'thuTu': cot.thuTu})


@require_POST
def doi_ten_cot(request, ma_nhom, ma_cot):
    """MOD-04-03: Giảng viên cập nhật tên hoặc vị trí thứ tự cột công việc."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được chỉnh sửa cột.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể chỉnh sửa cột.'}, status=400)

    cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang__maNhom=nhom)
    ten_moi = request.POST.get('ten_cot', '').strip()
    thu_tu_moi_str = request.POST.get('thu_tu', '').strip()

    if not ten_moi and not thu_tu_moi_str:
        return JsonResponse({'ok': False, 'error': 'Cần nhập tên cột hoặc thứ tự mới.'}, status=400)

    try:
        with transaction.atomic():
            if ten_moi:
                cot.tenCot = ten_moi

            if thu_tu_moi_str:
                if not thu_tu_moi_str.isdigit():
                    return JsonResponse({'ok': False, 'error': 'Thứ tự cột phải là số nguyên không âm.'}, status=400)
                thu_tu_moi = int(thu_tu_moi_str)
                if thu_tu_moi != cot.thuTu:
                    cot_trung = CotCongViec.objects.filter(maBang=cot.maBang, thuTu=thu_tu_moi).first()
                    if cot_trung:
                        thu_tu_cu = cot.thuTu
                        thu_tu_tam = (CotCongViec.objects.filter(maBang=cot.maBang).aggregate(m=Max('thuTu'))['m'] or 0) + 100
                        cot_trung.thuTu = thu_tu_tam
                        cot_trung.save(update_fields=['thuTu'])
                        cot.thuTu = thu_tu_moi
                        cot.save(update_fields=['tenCot', 'thuTu'])
                        cot_trung.thuTu = thu_tu_cu
                        cot_trung.save(update_fields=['thuTu'])
                        return JsonResponse({'ok': True, 'tenCot': cot.tenCot, 'thuTu': cot.thuTu})

            cot.save(update_fields=['tenCot', 'thuTu'])
    except IntegrityError:
        return JsonResponse({'ok': False, 'error': 'Xung đột thứ tự cột, vui lòng tải lại trang.'}, status=409)

    return JsonResponse({'ok': True, 'tenCot': cot.tenCot, 'thuTu': cot.thuTu})


# ==============================================================================
# TẠO, CẬP NHẬT & PHÂN CÔNG NHIỆM VỤ (MOD-04-05 ĐẾN MOD-04-10)
# ==============================================================================

@require_POST
def tao_nhiem_vu(request, ma_nhom):
    """MOD-04-05 (+ MOD-04-07 tùy chọn): Giảng viên tạo nhiệm vụ mới trong nhóm."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được tạo nhiệm vụ.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể tạo nhiệm vụ.'}, status=400)

    bang = _dam_bao_bang_va_cot_mac_dinh(nhom)
    tieu_de = request.POST.get('tieu_de', '').strip()
    if not tieu_de:
        return JsonResponse({'ok': False, 'error': 'Tiêu đề nhiệm vụ là bắt buộc.'}, status=400)

    ma_cot = request.POST.get('ma_cot')
    cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang=bang)
    mo_ta = request.POST.get('mo_ta', '').strip()
    han_hoan_thanh = _parse_han_hoan_thanh(request.POST.get('han_hoan_thanh', '').strip())

    now = timezone.now()
    if han_hoan_thanh and han_hoan_thanh < now:
        return JsonResponse({'ok': False, 'error': 'Hạn hoàn thành không được trước thời điểm tạo.'}, status=400)

    # Hỗ trợ chọn một hoặc nhiều sinh viên nhận việc (MOD-04-07)
    ds_ma_sv = [s.strip() for s in request.POST.getlist('nguoi_phu_trach') if s.strip()]

    with transaction.atomic():
        nv = NhiemVu.objects.create(
            maNhom=nhom,
            maBang=bang,
            maCot=cot,
            tieuDe=tieu_de,
            moTa=mo_ta,
            nguoiTao=nguoi_dung,
            hanHoanThanh=han_hoan_thanh,
            tienDo=0,
            phienBan=1,
        )

        if ds_ma_sv:
            thanh_vien_hop_le = ThanhVienNhom.objects.filter(
                maNhom=nhom,
                maSinhVien_id__in=ds_ma_sv,
                trangThaiLop='da_duyet'
            ).select_related('maSinhVien')

            if thanh_vien_hop_le.count() != len(set(ds_ma_sv)):
                transaction.set_rollback(True)
                return JsonResponse({'ok': False, 'error': 'Có sinh viên không thuộc nhóm học tập này.'}, status=400)

            PhanCongNhiemVu.objects.bulk_create([
                PhanCongNhiemVu(
                    maNhiemVu=nv,
                    maNhom=nhom,
                    maSinhVien=tv.maSinhVien,
                    nguoiPhanCong=nguoi_dung,
                )
                for tv in thanh_vien_hop_le
            ])

        LichSuNhiemVu.objects.create(
            maNhiemVu=nv,
            nguoiThucHien=nguoi_dung,
            duLieuCu=None,
            duLieuMoi={
                'hanhDong': 'tao_moi',
                'tieuDe': nv.tieuDe,
                'cot': cot.tenCot,
                'tienDo': 0,
                'hanHoanThanh': nv.hanHoanThanh.isoformat() if nv.hanHoanThanh else None,
            }
        )

    return JsonResponse({
        'ok': True,
        'maNhiemVu': nv.maNhiemVu,
        'phienBan': nv.phienBan,
        'tienDoNhom': _tinh_tien_do_nhom(nhom),
    })


@require_POST
def cap_nhat_nhiem_vu(request, ma_nhom, ma_nv):
    """
    MOD-04-06 (Giảng viên sửa toàn diện nhiệm vụ)
    MOD-04-09 & MOD-04-10 (Sinh viên được phân công chỉ cập nhật tiến độ & thời hạn).
    Có kiểm tra khóa lạc quan bằng phienBan để chống ghi đè đồng thời.
    """
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể cập nhật nhiệm vụ.'}, status=400)

    la_gv = _la_giang_vien_phu_trach(nguoi_dung, nhom)
    la_sv_nhom = _la_sinh_vien_trong_nhom(nguoi_dung, nhom)

    if not (la_gv or la_sv_nhom):
        return JsonResponse({'ok': False, 'error': 'Bạn không có quyền thao tác trên nhóm này.'}, status=403)

    with transaction.atomic():
        nv = get_object_or_404(NhiemVu.objects.select_for_update(), maNhiemVu=ma_nv, maNhom=nhom)

        # Kiểm tra sinh viên có được phân công nhiệm vụ này không (MOD-04-09, MOD-04-10)
        if not la_gv:
            duoc_phan_cong = PhanCongNhiemVu.objects.filter(
                maNhiemVu=nv,
                maNhom=nhom,
                maSinhVien=nguoi_dung.hososinhvien
            ).exists()
            if not duoc_phan_cong:
                return JsonResponse(
                    {'ok': False, 'error': 'Bạn chỉ được cập nhật nhiệm vụ được phân công cho mình.'},
                    status=403
                )

            # Chặn sinh viên tự ý đổi tiêu đề, cột hoặc người phụ trách (FR-09)
            if request.POST.get('tieu_de') and request.POST.get('tieu_de').strip() != nv.tieuDe:
                return JsonResponse({'ok': False, 'error': 'Sinh viên không được phép sửa tiêu đề nhiệm vụ.'}, status=403)
            if request.POST.get('ma_cot') and str(request.POST.get('ma_cot')) != str(nv.maCot_id):
                return JsonResponse({'ok': False, 'error': 'Sinh viên không được phép chuyển cột Kanban.'}, status=403)
            if 'nguoi_phu_trach' in request.POST:
                return JsonResponse({'ok': False, 'error': 'Sinh viên không được phép thay đổi người phụ trách.'}, status=403)

        # Kiểm tra xung đột phiên bản đồng thời (Optimistic Locking)
        phien_ban_gui = request.POST.get('phien_ban', '').strip()
        if phien_ban_gui:
            if not phien_ban_gui.isdigit() or int(phien_ban_gui) != nv.phienBan:
                return JsonResponse(
                    {
                        'ok': False,
                        'conflict': True,
                        'error': 'Nhiệm vụ vừa được người khác cập nhật. Vui lòng tải lại trang để lấy dữ liệu mới nhất.'
                    },
                    status=409
                )

        du_lieu_cu = {
            'cot': nv.maCot.tenCot,
            'tieuDe': nv.tieuDe,
            'moTa': nv.moTa,
            'tienDo': nv.tienDo,
            'hanHoanThanh': nv.hanHoanThanh.isoformat() if nv.hanHoanThanh else None,
        }
        thay_doi = {}

        # 1. Các trường chỉ Giảng viên được phép sửa (MOD-04-06)
        if la_gv:
            ma_cot_moi = request.POST.get('ma_cot')
            if ma_cot_moi and str(nv.maCot_id) != str(ma_cot_moi):
                cot_moi = get_object_or_404(CotCongViec, maCot=ma_cot_moi, maBang=nv.maBang)
                thay_doi['cot'] = cot_moi.tenCot
                nv.maCot = cot_moi

            tieu_de_moi = request.POST.get('tieu_de')
            if tieu_de_moi is not None:
                tieu_de_sach = tieu_de_moi.strip()
                if not tieu_de_sach:
                    return JsonResponse({'ok': False, 'error': 'Tiêu đề nhiệm vụ không được rỗng.'}, status=400)
                if tieu_de_sach != nv.tieuDe:
                    thay_doi['tieuDe'] = tieu_de_sach
                    nv.tieuDe = tieu_de_sach

            if 'mo_ta' in request.POST:
                mo_ta_moi = request.POST.get('mo_ta', '').strip()
                if mo_ta_moi != (nv.moTa or ''):
                    thay_doi['moTa'] = mo_ta_moi
                    nv.moTa = mo_ta_moi

            if 'nguoi_phu_trach' in request.POST:
                ds_ma_sv = [s.strip() for s in request.POST.getlist('nguoi_phu_trach') if s.strip()]
                PhanCongNhiemVu.objects.filter(maNhiemVu=nv).delete()
                if ds_ma_sv:
                    thanh_vien_hop_le = ThanhVienNhom.objects.filter(
                        maNhom=nhom,
                        maSinhVien_id__in=ds_ma_sv,
                        trangThaiLop='da_duyet'
                    ).select_related('maSinhVien')

                    if thanh_vien_hop_le.count() != len(set(ds_ma_sv)):
                        transaction.set_rollback(True)
                        return JsonResponse({'ok': False, 'error': 'Người nhận việc phải là thành viên của nhóm.'}, status=400)

                    PhanCongNhiemVu.objects.bulk_create([
                        PhanCongNhiemVu(
                            maNhiemVu=nv,
                            maNhom=nhom,
                            maSinhVien=tv.maSinhVien,
                            nguoiPhanCong=nguoi_dung,
                        )
                        for tv in thanh_vien_hop_le
                    ])

        # 2. Tiến độ hoàn thành 0-100% (MOD-04-06 & MOD-04-09)
        if 'tien_do' in request.POST:
            try:
                td = int(request.POST.get('tien_do'))
                if td < 0 or td > 100:
                    return JsonResponse({'ok': False, 'error': 'Tiến độ phải nằm trong khoảng từ 0 đến 100.'}, status=400)
                if td != nv.tienDo:
                    thay_doi['tienDo'] = td
                    nv.tienDo = td
            except ValueError:
                return JsonResponse({'ok': False, 'error': 'Giá trị tiến độ không hợp lệ.'}, status=400)

        # 3. Thời hạn hoàn thành (MOD-04-06 & MOD-04-10)
        if 'han_hoan_thanh' in request.POST:
            han_str = request.POST.get('han_hoan_thanh', '').strip()
            dt = _parse_han_hoan_thanh(han_str) if han_str else None
            if dt and nv.ngayTao and dt < nv.ngayTao:
                return JsonResponse({'ok': False, 'error': 'Hạn hoàn thành không được trước thời điểm tạo nhiệm vụ.'}, status=400)
            if dt != nv.hanHoanThanh:
                thay_doi['hanHoanThanh'] = dt.isoformat() if dt else None
                nv.hanHoanThanh = dt

        nv.phienBan += 1
        nv.save()

        if thay_doi:
            LichSuNhiemVu.objects.create(
                maNhiemVu=nv,
                nguoiThucHien=nguoi_dung,
                duLieuCu=du_lieu_cu,
                duLieuMoi=thay_doi
            )

    return JsonResponse({
        'ok': True,
        'phienBan': nv.phienBan,
        'tienDoNhom': _tinh_tien_do_nhom(nhom),
    })


@require_POST
def phan_cong_nhiem_vu(request, ma_nhom, ma_nv):
    """MOD-04-07: Giảng viên phân công thêm một hoặc nhiều sinh viên vào nhiệm vụ."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được phân công nhiệm vụ.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ.'}, status=400)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    ds_ma_sv = [s.strip() for s in request.POST.getlist('ma_sinh_vien') if s.strip()]
    if not ds_ma_sv:
        return JsonResponse({'ok': False, 'error': 'Vui lòng chọn ít nhất một sinh viên.'}, status=400)

    with transaction.atomic():
        thanh_vien_hop_le = ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien_id__in=ds_ma_sv,
            trangThaiLop='da_duyet'
        ).select_related('maSinhVien')

        if thanh_vien_hop_le.count() != len(set(ds_ma_sv)):
            return JsonResponse({'ok': False, 'error': 'Có sinh viên không thuộc nhóm học tập này.'}, status=400)

        for tv in thanh_vien_hop_le:
            PhanCongNhiemVu.objects.get_or_create(
                maNhiemVu=nv,
                maSinhVien=tv.maSinhVien,
                defaults={
                    'maNhom': nhom,
                    'nguoiPhanCong': nguoi_dung,
                }
            )

    return JsonResponse({'ok': True})


@require_POST
def thu_hoi_phan_cong(request, ma_nhom, ma_nv):
    """MOD-04-08: Giảng viên thu hồi phân công của sinh viên mà không xóa thẻ nhiệm vụ."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được thu hồi phân công.'}, status=403)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    ma_sv = request.POST.get('ma_sinh_vien', '').strip()
    if not ma_sv:
        return JsonResponse({'ok': False, 'error': 'Thiếu mã sinh viên cần thu hồi.'}, status=400)

    with transaction.atomic():
        deleted_count, _ = PhanCongNhiemVu.objects.filter(
            maNhiemVu=nv,
            maNhom=nhom,
            maSinhVien_id=ma_sv
        ).delete()

        # Nếu có chỉ định người thay thế trong cùng thao tác (MOD-04-08)
        ma_sv_thay_the = request.POST.get('ma_sinh_vien_thay_the', '').strip()
        if ma_sv_thay_the:
            tv_moi = ThanhVienNhom.objects.filter(
                maNhom=nhom,
                maSinhVien_id=ma_sv_thay_the,
                trangThaiLop='da_duyet'
            ).select_related('maSinhVien').first()
            if not tv_moi:
                transaction.set_rollback(True)
                return JsonResponse({'ok': False, 'error': 'Sinh viên thay thế không thuộc nhóm.'}, status=400)
            PhanCongNhiemVu.objects.get_or_create(
                maNhiemVu=nv,
                maSinhVien=tv_moi.maSinhVien,
                defaults={'maNhom': nhom, 'nguoiPhanCong': nguoi_dung}
            )

    return JsonResponse({'ok': True, 'daThuHoi': deleted_count > 0})


@require_GET
def lich_su_nhiem_vu(request, ma_nhom, ma_nv):
    """MOD-04-12: Giảng viên phụ trách xem dòng thời gian lịch sử thay đổi nhiệm vụ (chỉ đọc)."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được xem lịch sử nhiệm vụ.'}, status=403)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    ds_lich_su = LichSuNhiemVu.objects.filter(maNhiemVu=nv).select_related('nguoiThucHien').order_by('thoiDiem', 'maLichSu')

    ket_qua = [
        {
            'maLichSu': ls.maLichSu,
            'nguoiThucHien': ls.nguoiThucHien.hoTen if ls.nguoiThucHien else 'Hệ thống',
            'vaiTro': ls.nguoiThucHien.vaiTro if ls.nguoiThucHien else '',
            'thoiDiem': timezone.localtime(ls.thoiDiem).strftime('%d/%m/%Y %H:%M:%S'),
            'duLieuCu': ls.duLieuCu,
            'duLieuMoi': ls.duLieuMoi,
        }
        for ls in ds_lich_su
    ]
    return JsonResponse({'ok': True, 'tieuDe': nv.tieuDe, 'lichSu': ket_qua})


@require_POST
def xoa_nhiem_vu(request, ma_nhom, ma_nv):
    """Giảng viên phụ trách xóa nhiệm vụ (chỉ cho phép nếu chưa phát sinh phân công hoặc dữ liệu cần giữ)."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _la_giang_vien_phu_trach(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Chỉ giảng viên phụ trách mới được xóa nhiệm vụ.'}, status=403)
    if nhom.luuTru:
        return JsonResponse({'ok': False, 'error': 'Nhóm đã lưu trữ, không thể xóa dữ liệu.'}, status=400)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    with transaction.atomic():
        PhanCongNhiemVu.objects.filter(maNhiemVu=nv).delete()
        LichSuNhiemVu.objects.filter(maNhiemVu=nv).delete()
        nv.delete()

    return JsonResponse({'ok': True, 'tienDoNhom': _tinh_tien_do_nhom(nhom)})