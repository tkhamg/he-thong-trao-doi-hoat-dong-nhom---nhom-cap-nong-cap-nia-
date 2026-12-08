from django import forms
from django.core.exceptions import ValidationError

from core.models import HocKy, LopHocPhan


class TaoLopHocPhanForm(forms.Form):
    ky_hieu_lop = forms.CharField(
        label='Mã lớp học phần',
        max_length=50,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'autocomplete': 'off',
            'placeholder': 'Ví dụ: CS101-A1',
        }),
    )
    ten_lop_hoc_phan = forms.CharField(
        label='Tên lớp học phần',
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ví dụ: LẬP TRÌNH PYTHON',
        }),
    )

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)

    def clean_ky_hieu_lop(self):
        ky_hieu_lop = self.cleaned_data['ky_hieu_lop'].strip().upper()
        existing_courses = LopHocPhan.objects.filter(kyHieuLop__iexact=ky_hieu_lop)
        if self.instance:
            existing_courses = existing_courses.exclude(pk=self.instance.pk)
        if existing_courses.exists():
            raise ValidationError('Mã lớp học phần đã được sử dụng.')
        return ky_hieu_lop

    def clean_ten_lop_hoc_phan(self):
        return self.cleaned_data['ten_lop_hoc_phan'].strip()


class YeuCauThamGiaForm(forms.Form):
    ma_tham_gia = forms.CharField(
        label='Nhập mã tham gia lớp',
        max_length=6,
        min_length=6,
        strip=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'autocomplete': 'off',
            'placeholder': '6 ký tự chữ/số',
        }),
    )

    def clean_ma_tham_gia(self):
        return self.cleaned_data['ma_tham_gia'].strip().upper()
