import re
import secrets
import phonenumbers

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import CustomerProfile, Lead, PasswordRecoveryRequest

User = get_user_model()


class EmailAuthenticationForm(AuthenticationForm):
    """Allow accounts with a separate username to sign in using their email."""

    def clean(self):
        username = self.cleaned_data.get("username")
        if username and "@" in username:
            user = User._default_manager.filter(email__iexact=username).first()
            if user:
                self.cleaned_data["username"] = user.get_username()
        return super().clean()


class RegistrationForm(forms.ModelForm):
    password = forms.CharField(label="Пароль", widget=forms.PasswordInput, min_length=8)
    password_confirm = forms.CharField(label="Повторите пароль", widget=forms.PasswordInput)
    phone = forms.CharField(label="Телефон", max_length=40)

    class Meta:
        model = User
        fields = ("email", "first_name")
        labels = {"email": "Email", "first_name": "Имя"}

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("Аккаунт с таким email уже существует.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("password") != data.get("password_confirm"):
            self.add_error("password_confirm", "Пароли не совпадают.")
        elif data.get("password"):
            try:
                candidate_user = User(
                    username=data.get("email", ""),
                    email=data.get("email", ""),
                    first_name=data.get("first_name", ""),
                )
                validate_password(data["password"], candidate_user)
            except ValidationError as error:
                self.add_error("password", error)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["email"]
        user.email = self.cleaned_data["email"]
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
            CustomerProfile.objects.update_or_create(user=user, defaults={"phone": self.cleaned_data["phone"]})
        return user


class PasswordRecoveryRequestForm(forms.Form):
    email = forms.EmailField(label="Email аккаунта", max_length=254)


class DemoSetPasswordForm(SetPasswordForm):
    """Apply a new token nonce after a demo reset, invalidating prior links."""

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile, _ = CustomerProfile.objects.get_or_create(user=user)
            profile.password_reset_nonce = secrets.token_urlsafe(32)
            profile.save(update_fields=["password_reset_nonce"])
            PasswordRecoveryRequest.objects.filter(
                user=user,
                status=PasswordRecoveryRequest.Status.ISSUED,
            ).update(status=PasswordRecoveryRequest.Status.COMPLETED, completed_at=timezone.now())
        return user


class LeadForm(forms.ModelForm):
    contact_method = forms.ChoiceField(
        label="Как с вами связаться?",
        choices=Lead.ContactMethod.choices,
        initial=Lead.ContactMethod.PHONE,
        widget=forms.RadioSelect,
    )
    phone = forms.CharField(
        label="Номер телефона", max_length=40, required=False,
        help_text="Беларусь: +375 и 9 цифр · Россия: +7 и 10 цифр (можно начать с 8).",
        widget=forms.TextInput(attrs={
            "placeholder": "+375 29 123-45-67 или +7 999 123-45-67",
            "autocomplete": "tel",
            "inputmode": "tel",
            "maxlength": "22",
        }),
    )
    telegram_username = forms.CharField(
        label="Telegram username", max_length=33, required=False,
        help_text="Укажите username, например @autobridge_user. Менеджер свяжется с вами в Telegram.",
        widget=forms.TextInput(attrs={"placeholder": "@username", "autocomplete": "off", "maxlength": "33"}),
    )

    class Meta:
        model = Lead
        fields = ("name", "email", "contact_method", "phone", "telegram_username", "message")
        labels = {"name": "Имя", "email": "Email", "message": "Что вас интересует?"}
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name", "maxlength": "100"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "inputmode": "email"}),
            "message": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if not re.fullmatch(r"[A-Za-zА-Яа-яЁё]+(?: [A-Za-zА-Яа-яЁё]+)*", name):
            raise forms.ValidationError("Имя может содержать только русские и английские буквы и пробелы.")
        return name

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_phone(self):
        phone = self.cleaned_data.get("phone", "").strip()
        if self.cleaned_data.get("contact_method") != Lead.ContactMethod.PHONE:
            return ""
        if not phone:
            return ""
        compact = re.sub(r"[\s().-]", "", phone)
        if not re.fullmatch(r"\+?\d+", compact):
            raise forms.ValidationError("В номере разрешены только цифры и знак + в начале.")
        if compact.startswith("8") and len(compact) == 11:
            compact = "+7" + compact[1:]
        elif not compact.startswith("+"):
            compact = "+" + compact

        if compact.startswith("+375"):
            region = "BY"
        elif compact.startswith("+7"):
            region = "RU"
        else:
            raise forms.ValidationError("Поддерживаются только номера Беларуси (+375) и России (+7 или 8 в начале).")

        try:
            parsed = phonenumbers.parse(compact, None)
        except phonenumbers.NumberParseException:
            raise forms.ValidationError("Проверьте код страны и длину номера.")
        if not phonenumbers.is_valid_number_for_region(parsed, region):
            if region == "BY":
                message = "Введите корректный белорусский номер: +375 и 9 цифр национального номера."
            else:
                message = "Введите корректный российский номер: +7 и 10 цифр национального номера (или 8 и 10 цифр)."
            raise forms.ValidationError(message)
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)

    def clean_telegram_username(self):
        username = self.cleaned_data.get("telegram_username", "").strip().removeprefix("@").strip()
        if self.cleaned_data.get("contact_method") != Lead.ContactMethod.TELEGRAM:
            return ""
        if not username:
            return ""
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username):
            raise forms.ValidationError("Введите Telegram username длиной от 5 до 32 символов или выберите телефон.")
        return f"@{username}"

    def clean(self):
        data = super().clean()
        method = data.get("contact_method")
        if method == Lead.ContactMethod.PHONE and not data.get("phone"):
            self.add_error("phone", "Укажите номер телефона для связи.")
        elif method == Lead.ContactMethod.TELEGRAM and not data.get("telegram_username"):
            self.add_error("telegram_username", "Укажите Telegram username для связи.")
        return data


class CalculatorForm(forms.Form):
    vehicle_price_usd = forms.DecimalField(label="Цена автомобиля, USD", min_value=1, max_value=10_000_000, max_digits=12, decimal_places=2)
    vehicle_year = forms.IntegerField(label="Год автомобиля", min_value=1990, max_value=2027)
    vehicle_month = forms.IntegerField(label="Месяц выпуска", min_value=1, max_value=12, initial=1)
    us_state_port = forms.ChoiceField(
        label="Порт отправки в США",
        choices=[("", "Выберите порт"), ("Port of Los Angeles, CA", "Лос-Анджелес, Калифорния"),
                 ("Port of Baltimore, MD", "Балтимор, Мэриленд")],
        required=False,
    )
    engine_type = forms.ChoiceField(label="Тип двигателя", choices=[
        ("gasoline", "Бензин"), ("diesel", "Дизель"), ("hybrid", "Гибрид"),
        ("electric", "Электро"),
    ])
    engine_volume_cc = forms.IntegerField(label="Объём двигателя, см³", min_value=1, max_value=10000, required=False)

    def clean(self):
        data = super().clean()
        if data.get("engine_type") != "electric" and data.get("engine_volume_cc") is None:
            self.add_error("engine_volume_cc", "Укажите объём двигателя. Для электромобиля оставьте поле пустым.")
        return data

