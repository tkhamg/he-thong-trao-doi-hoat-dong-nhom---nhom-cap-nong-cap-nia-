from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Avg, Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.contrib import messages
from core.models import (
    NhomHocTap, ThanhVienNhom, BangCongViec, CotCongViec,
    NhiemVu, PhanCongNhiemVu, LichSuNhiemVu, PhienDangNhap, HoSoSinhVien
)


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


def _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
    """Kiểm tra người dùng có phải thành viên nhóm hoặc giảng viên phụ trách lớp không."""
    if nguoi_dung.vaiTro == 'quan_tri_vien':
        return True
    if hasattr(nguoi_dung, 'hosogiangvien') and nhom.maLopHocPhan.maGiangVien_id == nguoi_dung.hosogiangvien.pk:
        return True
    if hasattr(nguoi_dung, 'hososinhvien'):
        return ThanhVienNhom.objects.filter(
            maNhom=nhom,
            maSinhVien=nguoi_dung.hososinhvien
        ).exists()
    return False


def _tinh_tien_do_nhom(nhom):
    tb = NhiemVu.objects.filter(maNhom=nhom).aggregate(tb=Avg('tienDo'))['tb']
    return round(tb or 0, 1)


def _tao_bang_mac_dinh(nhom):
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


def danh_sach_kanban(request):
    """MOD-04-01: Danh sách các nhóm học tập và bảng Kanban người dùng đang tham gia."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để truy cập không gian Kanban.")
        return redirect('accounts:login')

    if nguoi_dung.vaiTro == 'giang_vien' and hasattr(nguoi_dung, 'hosogiangvien'):
        ds_nhom = NhomHocTap.objects.select_related('maLopHocPhan').filter(
            maLopHocPhan__maGiangVien=nguoi_dung.hosogiangvien
        )
    elif hasattr(nguoi_dung, 'hososinhvien'):
        nhom_ids = ThanhVienNhom.objects.filter(
            maSinhVien=nguoi_dung.hososinhvien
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
    """Màn hình 14: Giảng viên theo dõi tiến độ và cảnh báo trễ hạn của các nhóm trong lớp học phần."""
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để xem báo cáo tiến độ.")
        return redirect('accounts:login')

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


def kanban_board(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        messages.warning(request, "Vui lòng đăng nhập để truy cập bảng Kanban.")
        return redirect('accounts:login')

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
        messages.error(request, "Bạn không thuộc nhóm học tập này.")
        return redirect('kanban:danh_sach')

    bang = _tao_bang_mac_dinh(nhom)
    cac_cot = CotCongViec.objects.filter(maBang=bang).order_by('thuTu')
    thanh_vien = ThanhVienNhom.objects.filter(maNhom=nhom).select_related('maSinhVien__maTaiKhoan')

    du_lieu_cot = []
    for cot in cac_cot:
        ds_nv = NhiemVu.objects.filter(maCot=cot).prefetch_related(
            'phancongnhiemvu_set__maSinhVien__maTaiKhoan'
        ).order_by('maNhiemVu')
        for nv in ds_nv:
            pc = nv.phancongnhiemvu_set.first()
            nv.nguoiPhuTrach = pc.maSinhVien if pc else None
        du_lieu_cot.append({
            'cot': cot,
            'nhiem_vu': ds_nv,
        })

    return render(request, 'kanban/board.html', {
        'nhom': nhom,
        'bang': bang,
        'du_lieu_cot': du_lieu_cot,
        'cac_cot': cac_cot,
        'thanh_vien': thanh_vien,
        'tien_do_nhom': _tinh_tien_do_nhom(nhom),
        'now': timezone.now(),
    })


@require_POST
def tao_cot(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Không có quyền thao tác trên nhóm này.'}, status=403)

    bang = _tao_bang_mac_dinh(nhom)
    ten_cot = request.POST.get('ten_cot', '').strip()
    if not ten_cot:
        return JsonResponse({'ok': False, 'error': 'Tên cột không được để trống.'}, status=400)

    thu_tu_max = CotCongViec.objects.filter(maBang=bang).aggregate(m=Max('thuTu'))['m'] or 0
    cot = CotCongViec.objects.create(maBang=bang, tenCot=ten_cot, thuTu=thu_tu_max + 1)
    return JsonResponse({'ok': True, 'maCot': cot.maCot, 'tenCot': cot.tenCot})


@require_POST
def doi_ten_cot(request, ma_nhom, ma_cot):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Không có quyền thao tác trên nhóm này.'}, status=403)

    cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang__maNhom=nhom)
    ten_moi = request.POST.get('ten_cot', '').strip()
    if not ten_moi:
        return JsonResponse({'ok': False, 'error': 'Tên cột mới không hợp lệ.'}, status=400)

    cot.tenCot = ten_moi
    cot.save(update_fields=['tenCot'])
    return JsonResponse({'ok': True, 'tenCot': cot.tenCot})


@require_POST
def tao_nhiem_vu(request, ma_nhom):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Không có quyền thao tác trên nhóm này.'}, status=403)

    bang = _tao_bang_mac_dinh(nhom)
    tieu_de = request.POST.get('tieu_de', '').strip()
    if not tieu_de:
        return JsonResponse({'ok': False, 'error': 'Tiêu đề nhiệm vụ là bắt buộc.'}, status=400)

    ma_cot = request.POST.get('ma_cot')
    cot = get_object_or_404(CotCongViec, maCot=ma_cot, maBang=bang)
    mo_ta = request.POST.get('mo_ta', '').strip()
    han_str = request.POST.get('han_hoan_thanh', '').strip()
    ma_sv = request.POST.get('nguoi_phu_trach', '').strip()

    han_hoan_thanh = parse_datetime(han_str) if han_str else None
    if han_hoan_thanh and timezone.is_naive(han_hoan_thanh):
        han_hoan_thanh = timezone.make_aware(han_hoan_thanh)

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
        )
        if ma_sv:
            tv = ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien_id=ma_sv).select_related('maSinhVien').first()
            if tv:
                PhanCongNhiemVu.objects.create(
                    maNhiemVu=nv,
                    maNhom=nhom,
                    maSinhVien=tv.maSinhVien,
                    nguoiPhanCong=nguoi_dung,
                )
        LichSuNhiemVu.objects.create(
            maNhiemVu=nv,
            nguoiThucHien=nguoi_dung,
            duLieuCu=None,
            duLieuMoi={'hanhDong': 'tao_moi', 'tieuDe': nv.tieuDe, 'cot': cot.tenCot}
        )

    return JsonResponse({'ok': True, 'maNhiemVu': nv.maNhiemVu, 'tienDoNhom': _tinh_tien_do_nhom(nhom)})


@require_POST
def cap_nhat_nhiem_vu(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Không có quyền thao tác trên nhóm này.'}, status=403)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    du_lieu_cu = {'cot': nv.maCot.tenCot, 'tieuDe': nv.tieuDe, 'tienDo': nv.tienDo}
    thay_doi = {}

    with transaction.atomic():
        ma_cot_moi = request.POST.get('ma_cot')
        if ma_cot_moi and str(nv.maCot_id) != str(ma_cot_moi):
            cot_moi = get_object_or_404(CotCongViec, maCot=ma_cot_moi, maBang__maNhom=nhom)
            thay_doi['cot'] = cot_moi.tenCot
            nv.maCot = cot_moi

        tieu_de_moi = request.POST.get('tieu_de')
        if tieu_de_moi is not None and tieu_de_moi.strip() and tieu_de_moi.strip() != nv.tieuDe:
            thay_doi['tieuDe'] = tieu_de_moi.strip()
            nv.tieuDe = tieu_de_moi.strip()

        if 'mo_ta' in request.POST:
            nv.moTa = request.POST.get('mo_ta', '').strip()

        if 'tien_do' in request.POST:
            try:
                td = max(0, min(100, int(request.POST.get('tien_do'))))
                if td != nv.tienDo:
                    thay_doi['tienDo'] = td
                    nv.tienDo = td
            except ValueError:
                pass

        if 'han_hoan_thanh' in request.POST:
            han_str = request.POST.get('han_hoan_thanh', '').strip()
            if han_str:
                dt = parse_datetime(han_str)
                if dt and timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
                nv.hanHoanThanh = dt
            else:
                nv.hanHoanThanh = None

        if 'nguoi_phu_trach' in request.POST:
            ma_sv = request.POST.get('nguoi_phu_trach', '').strip()
            PhanCongNhiemVu.objects.filter(maNhiemVu=nv).delete()
            if ma_sv:
                tv = ThanhVienNhom.objects.filter(maNhom=nhom, maSinhVien_id=ma_sv).select_related('maSinhVien').first()
                if tv:
                    PhanCongNhiemVu.objects.create(
                        maNhiemVu=nv,
                        maNhom=nhom,
                        maSinhVien=tv.maSinhVien,
                        nguoiPhanCong=nguoi_dung,
                    )

        nv.phienBan += 1
        nv.save()
        if thay_doi:
            LichSuNhiemVu.objects.create(
                maNhiemVu=nv,
                nguoiThucHien=nguoi_dung,
                duLieuCu=du_lieu_cu,
                duLieuMoi=thay_doi
            )

    return JsonResponse({'ok': True, 'tienDoNhom': _tinh_tien_do_nhom(nhom)})


@require_POST
def xoa_nhiem_vu(request, ma_nhom, ma_nv):
    nguoi_dung = _lay_nguoi_thao_tac(request)
    if not nguoi_dung:
        return JsonResponse({'ok': False, 'error': 'Phiên đăng nhập đã hết hạn.'}, status=401)

    nhom = get_object_or_404(NhomHocTap, maNhom=ma_nhom)
    if not _kiem_tra_thanh_vien_nhom(nguoi_dung, nhom):
        return JsonResponse({'ok': False, 'error': 'Không có quyền thao tác trên nhóm này.'}, status=403)

    nv = get_object_or_404(NhiemVu, maNhiemVu=ma_nv, maNhom=nhom)
    with transaction.atomic():
        LichSuNhiemVu.objects.filter(maNhiemVu=nv).delete()
        PhanCongNhiemVu.objects.filter(maNhiemVu=nv).delete()
        nv.delete()

    return JsonResponse({'ok': True, 'tienDoNhom': _tinh_tien_do_nhom(nhom)})