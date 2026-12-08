from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

from .models import BlogPost, Comment

INPUT_CLASS = "form-control"


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": INPUT_CLASS, "placeholder": "用户名", "autofocus": True}
        )
        self.fields["password"].widget.attrs.update(
            {"class": INPUT_CLASS, "placeholder": "密码"}
        )


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        label="邮箱",
        required=True,
        widget=forms.EmailInput(
            attrs={"class": INPUT_CLASS, "placeholder": "you@example.com"}
        ),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": INPUT_CLASS, "placeholder": "3-150 个字符，支持字母/数字/@/./+/-/_"}
        )
        for name in ("password1", "password2"):
            self.fields[name].widget.attrs.update({"class": INPUT_CLASS})

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if len(username) < 3:
            raise forms.ValidationError("用户名至少 3 个字符")
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("该用户名已被注册")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("该邮箱已被注册")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


class BlogForm(forms.ModelForm):
    class Meta:
        model = BlogPost
        fields = ("title", "category", "content", "summary")
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "id": "title",
                    "placeholder": "请输入博客标题，或点击右侧 AI 优化",
                }
            ),
            "category": forms.Select(attrs={"class": "form-select", "id": "category"}),
            "content": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "id": "content",
                    "rows": 12,
                    "placeholder": "请输入博客正文（至少 20 字）...",
                }
            ),
            "summary": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "id": "summary",
                    "rows": 2,
                    "placeholder": "留空则发布时自动由 AI 生成",
                }
            ),
        }

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        if len(title) < 2:
            raise forms.ValidationError("标题至少 2 个字符")
        return title

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if len(content) < 20:
            raise forms.ValidationError("正文至少 20 个字符")
        return content

    def clean_summary(self):
        summary = (self.cleaned_data.get("summary") or "").strip()
        if len(summary) > 500:
            raise forms.ValidationError("摘要不能超过 500 字")
        return summary


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("content",)
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "id": "content",
                    "rows": 3,
                    "placeholder": "说点什么吧...",
                }
            )
        }

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if not content:
            raise forms.ValidationError("评论内容不能为空")
        if len(content) > 1000:
            raise forms.ValidationError("评论不能超过 1000 字")
        return content
