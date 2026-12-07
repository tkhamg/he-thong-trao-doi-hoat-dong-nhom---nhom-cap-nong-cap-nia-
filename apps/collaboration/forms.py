from django import forms

from .models import GroupDocument, GroupMessage


class MessageForm(forms.ModelForm):
    class Meta:
        model = GroupMessage
        fields = ["content"]

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if not content:
            raise forms.ValidationError("Tin nhắn không được để trống.")
        return content


class DocumentUploadForm(forms.ModelForm):
    class Meta:
        model = GroupDocument
        fields = ["file"]  # validators size/extension nằm trên model field