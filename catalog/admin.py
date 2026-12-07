import csv
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from django import forms
from django.contrib import admin, messages
from django.db.models import Q
from django.utils.html import format_html
from django.shortcuts import redirect, render
from django.urls import path, reverse

from .copart_csv import import_copart_csv, preview_copart_csv
from .models import CopartImportRun, CostSettings, CustomerProfile, Lead, LeadStatusHistory, ManagerTelegramAccount, TelegramConversation, TelegramMessage, TelegramUpdateReceipt, Vehicle


class CopartUploadForm(forms.Form):
    csv_file = forms.FileField(label="CSV Sales Data")

    def clean_csv_file(self):
        uploaded = self.cleaned_data["csv_file"]
        if not uploaded.name.lower().endswith(".csv"):
            raise forms.ValidationError("Загрузите файл с расширением .csv")
        if uploaded.size > 200 * 1024 * 1024:
            raise forms.ValidationError("Размер файла не должен превышать 200 МБ.")
        return uploaded


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("image_preview", "lot_number", "year", "make", "model", "current_bid_usd", "status", "imported_at")
    list_filter = ("status", "make", "year", "primary_damage")
    search_fields = ("lot_number", "vin", "make", "model")
    readonly_fields = ("imported_at", "image_preview")
    fields = ("lot_number", "vin", "year", "make", "model", "engine_type", "engine_volume_l", "odometer_miles", "primary_damage", "sale_date", "sale_location", "current_bid_usd", "status", "lot_url", "image", "image_url", "image_preview", "imported_at")
    change_list_template = "admin/catalog/vehicle/change_list.html"

    @admin.display(description="Фото")
    def image_preview(self, obj):
        if not obj or not obj.pk:
            return "Сохраните автомобиль, чтобы увидеть фото."
        image_url = obj.image.url if obj.image else obj.image_url
        if not image_url:
            return "Фото не загружено — на сайте будет показан плейсхолдер."
        return format_html('<img src="{}" alt="{}" style="max-height:90px;max-width:160px;object-fit:cover;border-radius:6px">', image_url, str(obj))

    def get_urls(self):
        custom = [path("copart-import/", self.admin_site.admin_view(self.import_view), name="catalog_vehicle_copart_import")]
        return custom + super().get_urls()

    @staticmethod
    def _staging_dir():
        directory = Path(tempfile.gettempdir()) / "autobridge-copart-previews"
        directory.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - 6 * 60 * 60
        for stale_file in directory.glob("*.csv"):
            try:
                if stale_file.stat().st_mtime < cutoff:
                    stale_file.unlink()
            except OSError:
                pass
        return directory

    @classmethod
    def _staged_path(cls, token):
        if not token or len(token) != 32 or any(ch not in "0123456789abcdef" for ch in token):
            return None
        return cls._staging_dir() / f"{token}.csv"

    @classmethod
    def _clear_preview(cls, request):
        staged = request.session.pop("copart_import_preview", None)
        if staged:
            path = cls._staged_path(staged.get("token"))
            if path:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    def import_view(self, request):
        form = CopartUploadForm()
        preview = None
        staged = request.session.get("copart_import_preview")

        if request.method == "POST":
            action = request.POST.get("action", "preview")
            if action == "cancel":
                self._clear_preview(request)
                messages.info(request, "Предпросмотр импорта отменён. Каталог не изменён.")
                return redirect(reverse("admin:catalog_vehicle_copart_import"))

            if action == "confirm":
                submitted_token = request.POST.get("token", "")
                if not staged or submitted_token != staged.get("token"):
                    messages.error(request, "Предпросмотр импорта устарел. Загрузите CSV ещё раз.")
                    self._clear_preview(request)
                    return redirect(reverse("admin:catalog_vehicle_copart_import"))
                path = self._staged_path(staged.get("token"))
                if not path or not path.is_file() or time.time() - path.stat().st_mtime > 6 * 60 * 60:
                    self._clear_preview(request)
                    messages.error(request, "Временный файл предпросмотра истёк. Загрузите CSV ещё раз.")
                    return redirect(reverse("admin:catalog_vehicle_copart_import"))
                try:
                    with path.open("rb") as staged_file:
                        result = import_copart_csv(staged_file, filename=staged.get("filename"))
                except (UnicodeDecodeError, csv.Error, ValueError) as error:
                    messages.error(request, f"Не удалось импортировать CSV: {error}")
                    return redirect(reverse("admin:catalog_vehicle_copart_import"))
                self._clear_preview(request)
                self.message_user(
                    request,
                    f"Импорт завершён: добавлено {result['created']}, обновлено {result['updated']}, "
                    f"пропущено {result['skipped']}.",
                    level=messages.SUCCESS,
                )
                return redirect(reverse("admin:catalog_vehicle_changelist"))

            form = CopartUploadForm(request.POST, request.FILES)
            if form.is_valid():
                self._clear_preview(request)
                token = uuid.uuid4().hex
                path = self._staged_path(token)
                try:
                    with path.open("wb") as staged_file:
                        for chunk in form.cleaned_data["csv_file"].chunks():
                            staged_file.write(chunk)
                    with path.open("rb") as staged_file:
                        preview = preview_copart_csv(staged_file)
                except (UnicodeDecodeError, csv.Error, ValueError) as error:
                    path.unlink(missing_ok=True)
                    form.add_error("csv_file", str(error))
                else:
                    staged = {"token": token, "filename": form.cleaned_data["csv_file"].name}
                    request.session["copart_import_preview"] = staged
                    return redirect(reverse("admin:catalog_vehicle_copart_import"))

        if request.method == "GET" and staged:
            path = self._staged_path(staged.get("token"))
            if not path or not path.is_file() or time.time() - path.stat().st_mtime > 6 * 60 * 60:
                self._clear_preview(request)
                messages.warning(request, "Предпросмотр CSV истёк. Загрузите файл ещё раз.")
            else:
                try:
                    with path.open("rb") as staged_file:
                        preview = preview_copart_csv(staged_file)
                except (UnicodeDecodeError, csv.Error, ValueError) as error:
                    self._clear_preview(request)
                    messages.error(request, f"Не удалось прочитать CSV: {error}")

        context = {
            **self.admin_site.each_context(request),
            "title": "Импорт Copart CSV",
            "opts": self.model._meta,
            "form": form,
            "preview": preview,
            "staged": request.session.get("copart_import_preview"),
            "preview_row_limit": 100,
        }
        return render(request, "admin/catalog/vehicle/copart_import.html", context)


@admin.register(CopartImportRun)
class CopartImportRunAdmin(admin.ModelAdmin):
    list_display = ("started_at", "filename", "total_rows", "created_count", "updated_count", "skipped_count")
    readonly_fields = tuple(field.name for field in CopartImportRun._meta.fields)
    ordering = ("-started_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(CostSettings)
class CostSettingsAdmin(admin.ModelAdmin):
    list_display = ("usd_byn_rate", "eur_byn_rate", "auction_fee_usd", "us_delivery_usd", "ocean_delivery_usd", "ev_quota_available", "updated_at")
    fieldsets = (("Ссылки на соцсети", {"fields": ("telegram_url", "instagram_url")}),
                 ("Курсы (резерв при недоступности НБРБ)", {"fields": ("usd_byn_rate", "eur_byn_rate", "fallback_rate_date")}),
                 ("Средние расходы на доставку", {"fields": ("auction_fee_usd", "us_delivery_usd", "ocean_delivery_usd", "europe_minsk_usd", "logistics_reserve_percent")}),
                 ("Платежи в Беларуси", {"fields": ("customs_clearance_byn", "recycling_upto3_byn", "recycling_over3_byn", "recycling_ev_upto3_byn", "recycling_ev_over3_byn")}),
                 ("Электромобили", {"fields": ("ev_quota_available", "ev_duty_percent", "ev_vat_percent_over5")}))
    def has_add_permission(self, request):
        return not CostSettings.objects.exists()


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "contact_method", "phone", "telegram_username", "email", "vehicle", "status", "assigned_to", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("name", "phone", "telegram_username", "email", "vehicle__lot_number")
    list_editable = ("status", "assigned_to")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("user", "vehicle", "assigned_to")


@admin.register(LeadStatusHistory)
class LeadStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ("lead", "old_status", "new_status", "changed_by", "changed_at")
    readonly_fields = tuple(field.name for field in LeadStatusHistory._meta.fields)
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "telegram_chat_id")
    search_fields = ("user__email", "user__first_name", "phone")


@admin.register(TelegramConversation)
class TelegramConversationAdmin(admin.ModelAdmin):
    list_display = ("chat_id", "name", "phone", "stage", "notification_error", "updated_at")
    list_filter = ("stage",)
    search_fields = ("chat_id", "name", "phone")


@admin.register(TelegramMessage)
class TelegramMessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "direction", "delivery_status", "created_at")
    readonly_fields = tuple(field.name for field in TelegramMessage._meta.fields)


@admin.register(ManagerTelegramAccount)
class ManagerTelegramAccountAdmin(admin.ModelAdmin):
    list_display = ("user", "chat_id", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("user__username", "user__email", "chat_id")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["queryset"] = db_field.remote_field.model.objects.filter(is_active=True).filter(
                Q(is_staff=True) | Q(groups__name="manager")
            ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(TelegramUpdateReceipt)
class TelegramUpdateReceiptAdmin(admin.ModelAdmin):
    list_display = ("update_id", "status", "attempt_count", "error_code", "updated_at")
    list_filter = ("status",)
    search_fields = ("update_id", "error_code")
    readonly_fields = tuple(field.name for field in TelegramUpdateReceipt._meta.fields)
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
