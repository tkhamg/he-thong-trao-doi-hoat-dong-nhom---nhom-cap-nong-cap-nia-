from django import forms
from .models import TaiLieu, ThaoLuan
from .validators import validate_file_size_and_ext


class ThaoLuanForm(forms.ModelForm):
    file_dinh_kem = forms.FileField(required=False, validators=[validate_file_size_and_ext])

    class Meta:
        model = ThaoLuan
        fields = ["noi_dung", "file_dinh_kem"]
        widgets = {
            "noi_dung": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Nhập nội dung trao đổi...",
                "autocomplete": "off",
                "style": "border-radius: 8px; padding: 9px 14px;",
            })
        }


class TaiLieuForm(forms.ModelForm):
    tep_tin = forms.FileField(required=False, validators=[validate_file_size_and_ext])

    class Meta:
        model = TaiLieu
        fields = ["tieu_de", "mo_ta", "tep_tin", "lien_ket"]
        widgets = {
            "tieu_de": forms.TextInput(attrs={
                "class": "form-control form-control-sm",
                "placeholder": "VD: Báo cáo phân tích hệ thống v1",
            }),
            "mo_ta": forms.TextInput(attrs={
                "class": "form-control form-control-sm",
                "placeholder": "Ghi chú phiên bản hoặc nội dung...",
            }),
            "lien_ket": forms.URLInput(attrs={
                "class": "form-control form-control-sm",
                "placeholder": "https://drive.google.com/...",
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        tep_tin = cleaned_data.get("tep_tin")
        lien_ket = cleaned_data.get("lien_ket")
        if not tep_tin and not lien_ket:
            raise forms.ValidationError("Vui lòng chọn tệp tải lên hoặc nhập liên kết tài liệu.")
        return cleaned_data
