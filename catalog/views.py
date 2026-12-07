from decimal import Decimal, InvalidOperation
from datetime import timedelta
import hashlib
import re
import secrets

from django.core.cache import cache
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.conf import settings
from django.core.paginator import Paginator
from PIL import Image, UnidentifiedImageError
from django.db import transaction
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotFound, JsonResponse
from django.views.decorators.csrf import csrf_exempt
import json
import logging

from .forms import CalculatorForm, DemoSetPasswordForm, LeadForm, PasswordRecoveryRequestForm, RegistrationForm
from .models import CostEstimate, CostSettings, CustomerProfile, Lead, LeadStatusHistory, PasswordRecoveryRequest, TelegramConversation, TelegramMessage, Vehicle
from .calculator_logic import calculate_import
from .password_reset import demo_password_reset_token_generator
from .site_conversations import create_site_conversation
from .telegram_bot import TelegramUpdateInProgress, notify_assigned_manager, notify_managers, process_update, send_photo_to_conversation, send_to_conversation

logger = logging.getLogger(__name__)


def home(request):
    featured = Vehicle.objects.exclude(status=Vehicle.Status.UNAVAILABLE)[:6]
    return render(request, "catalog/home.html", {"featured": featured})


def catalog(request):
    vehicles = Vehicle.objects.exclude(status=Vehicle.Status.UNAVAILABLE)
    query = request.GET.get("q", "").strip().upper()[:32]
    query_error = ""
    if query:
        if not re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", query):
            query_error = "Введите VIN из 17 символов. Буквы I, O и Q не используются."
            vehicles = vehicles.none()
        else:
            vehicles = vehicles.filter(vin__iexact=query)
    make = request.GET.get("make", "").strip()[:100]
    model = request.GET.get("model", "").strip()[:120]
    if make:
        vehicles = vehicles.filter(make__iexact=make)
    if model:
        vehicles = vehicles.filter(model__icontains=model)
    engine_type = request.GET.get("engine_type", "").strip()
    if engine_type in Vehicle.EngineType.values:
        vehicles = vehicles.filter(engine_type=engine_type)
    for param, lookup, maximum in (("year_from", "year__gte", 2027), ("year_to", "year__lte", 2027),
                                   ("miles_to", "odometer_miles__lte", 10_000_000)):
        value = request.GET.get(param, "").strip()
        if value.isdigit() and (param == "miles_to" and int(value) <= maximum or param != "miles_to" and 1990 <= int(value) <= maximum):
            vehicles = vehicles.filter(**{lookup: int(value)})
    for param, lookup in (("price_from", "current_bid_usd__gte"), ("price_to", "current_bid_usd__lte")):
        value = request.GET.get(param, "").strip().replace(",", ".")
        if value:
            try:
                amount = Decimal(value)
                if 0 <= amount <= Decimal("10000000"):
                    vehicles = vehicles.filter(**{lookup: amount})
            except InvalidOperation:
                pass
    sort = request.GET.get("sort", "recent")
    sort_fields = {"recent": ("-sale_date", "-imported_at"), "price_asc": ("current_bid_usd", "-imported_at"),
                   "price_desc": ("-current_bid_usd", "-imported_at"), "year_desc": ("-year", "-imported_at"),
                   "mileage_asc": ("odometer_miles", "-imported_at")}
    if sort not in sort_fields:
        sort = "recent"
    vehicles = vehicles.order_by(*sort_fields[sort], "lot_number")
    query_params = request.GET.copy()
    query_params.pop("page", None)
    query_params.pop("primary_damage", None)
    filters = request.GET.copy()
    filters.pop("primary_damage", None)
    filters["q"] = query
    paginator = Paginator(vehicles, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    makes = Vehicle.objects.exclude(make="").values_list("make", flat=True).distinct().order_by("make")
    models = Vehicle.objects.exclude(model="")
    if make:
        models = models.filter(make__iexact=make)
    models = models.values_list("model", flat=True).distinct().order_by("model")
    return render(request, "catalog/catalog.html", {"page_obj": page_obj, "makes": makes, "models": models,
        "filters": filters, "query_error": query_error,
        "query_params": query_params.urlencode(),
        "engine_types": Vehicle.EngineType.choices, "sort_options": [(key, label) for key, label in
        (("recent", "Сначала актуальные"), ("price_asc", "Сначала дешевле"), ("price_desc", "Сначала дороже"),
         ("year_desc", "Сначала новее"), ("mileage_asc", "С меньшим пробегом"))], "sort": sort})


def vehicle_detail(request, pk):
    vehicle = get_object_or_404(Vehicle, pk=pk)
    form = LeadForm(initial={"name": request.user.first_name, "email": request.user.email} if request.user.is_authenticated else {})
    return render(request, "catalog/vehicle_detail.html", {"vehicle": vehicle, "form": form})


def request_vehicle(request, pk):
    vehicle = get_object_or_404(Vehicle, pk=pk)
    if request.method != "POST":
        return redirect("vehicle_detail", pk=pk)
    form = LeadForm(request.POST)
    if form.is_valid():
        lead = form.save(commit=False)
        lead.vehicle = vehicle
        if request.user.is_authenticated:
            lead.user = request.user
        lead.save()
        LeadStatusHistory.objects.create(lead=lead, new_status=lead.status)
        conversation = create_site_conversation(lead)
        notify_managers(lead)
        return redirect("telegram_connect_prompt", lead_id=lead.pk, token=conversation.telegram_link_token)
    return render(request, "catalog/vehicle_detail.html", {"vehicle": vehicle, "form": form})


def calculate(request):
    settings = CostSettings.current()
    lead_form = LeadForm(initial={"name": request.user.first_name, "email": request.user.email} if request.user.is_authenticated else {})
    vehicle = None
    vehicle_id = request.GET.get("vehicle") or request.POST.get("vehicle")
    if vehicle_id and vehicle_id.isdigit():
        vehicle = Vehicle.objects.filter(pk=int(vehicle_id)).first()

    # A quote request is tied to the estimate held in this browser session; users
    # cannot attach another customer's estimate by changing a posted ID.
    if request.method == "POST" and request.POST.get("action") == "submit_lead":
        lead_form = LeadForm(request.POST)
        estimate_id = request.session.get("last_estimate_id")
        estimate = CostEstimate.objects.select_related("vehicle").filter(pk=estimate_id).first() if estimate_id else None
        if not estimate:
            messages.error(request, "Сначала рассчитайте стоимость автомобиля, затем отправьте заявку.")
            return redirect("calculator")
        if estimate.user_id and request.user.is_authenticated and estimate.user_id != request.user.pk:
            messages.error(request, "Этот расчёт создан в другом аккаунте. Выполните новый расчёт.")
            return redirect("calculator")
        if lead_form.is_valid():
            lead = lead_form.save(commit=False)
            lead.estimate = estimate
            lead.vehicle = estimate.vehicle
            if request.user.is_authenticated:
                lead.user = request.user
                if estimate.user_id is None:
                    estimate.user = request.user
                    estimate.save(update_fields=["user"])
            lead.save()
            LeadStatusHistory.objects.create(lead=lead, new_status=lead.status)
            conversation = create_site_conversation(lead)
            notify_managers(lead)
            request.session.pop("last_estimate_id", None)
            return redirect("telegram_connect_prompt", lead_id=lead.pk, token=conversation.telegram_link_token)
        # Keep the existing quote visible while showing validation errors.
        calculation = {
            "age_label": estimate.calculation_details.get("age_label", "расчёт выполнен"),
            "share": estimate.calculation_details.get("customs_share_percent", "—"),
            "explanations": estimate.calculation_details.get("explanations", []),
        }
        return render(request, "catalog/calculator.html", {
            "form": CalculatorForm(), "lead_form": lead_form, "settings": settings,
            "vehicle": estimate.vehicle, "estimate": estimate, "calculation": calculation,
        })

    initial = {}
    if vehicle:
        if vehicle.current_bid_usd: initial["vehicle_price_usd"] = vehicle.current_bid_usd
        if vehicle.year: initial["vehicle_year"] = vehicle.year
        if vehicle.engine_type: initial["engine_type"] = vehicle.engine_type
        if vehicle.engine_volume_l is not None: initial["engine_volume_cc"] = int(vehicle.engine_volume_l * 1000)
    form = CalculatorForm(request.POST or None, initial=initial)
    estimate = calculation = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        calculation = calculate_import(settings, data)
        estimate = CostEstimate.objects.create(
            user=request.user if request.user.is_authenticated else None, vehicle=vehicle,
            vehicle_year=data["vehicle_year"], production_month=data["vehicle_month"],
            engine_type=data["engine_type"], engine_volume_cc=data.get("engine_volume_cc") or 0,
            engine_volume_l=(Decimal(data["engine_volume_cc"]) / 1000 if data.get("engine_volume_cc") else None),
            us_state_port=data.get("us_state_port", ""), vehicle_price_usd=data["vehicle_price_usd"],
            auction_fee_usd=calculation["auction"], us_delivery_usd=calculation["us_delivery"],
            ocean_delivery_usd=calculation["ocean"], other_costs_usd=calculation["eu_minsk"] + calculation["reserve"],
            usd_byn_rate=calculation["usd_rate"], eur_byn_rate=calculation["eur_rate"], exchange_rate_date=calculation["rate_date"],
            customs_value_eur=calculation["customs_value_eur"], customs_duty_eur=calculation["duty_eur"], ev_vat_eur=calculation["vat_eur"],
            europe_minsk_usd=calculation["eu_minsk"], logistics_reserve_usd=calculation["reserve"],
            customs_clearance_byn=calculation["clearance"], recycling_fee_byn=calculation["recycling"],
            age_months=calculation["age_months"], calculation_details={
                **calculation["details"],
                "customs_share_percent": str(calculation["share"]),
                "explanations": calculation["explanations"],
            },
            total_usd=calculation["total_usd"], total_byn=calculation["total_byn"],
        )
        request.session["last_estimate_id"] = estimate.pk
        lead_form = LeadForm(initial={"name": request.user.first_name, "email": request.user.email} if request.user.is_authenticated else {})
    return render(request, "catalog/calculator.html", {"form": form, "lead_form": lead_form, "settings": settings, "vehicle": vehicle,
                                                         "estimate": estimate, "calculation": calculation})


def contacts(request):
    form = LeadForm(request.POST or None, initial={"name": request.user.first_name, "email": request.user.email} if request.user.is_authenticated else {})
    if request.method == "POST" and form.is_valid():
        lead = form.save(commit=False)
        estimate_id = request.session.pop("last_estimate_id", None)
        if estimate_id:
            lead.estimate = CostEstimate.objects.filter(pk=estimate_id).first()
        if request.user.is_authenticated:
            lead.user = request.user
        lead.save()
        LeadStatusHistory.objects.create(lead=lead, new_status=lead.status)
        conversation = create_site_conversation(lead)
        notify_managers(lead)
        return redirect("telegram_connect_prompt", lead_id=lead.pk, token=conversation.telegram_link_token)
    return render(request, "catalog/contacts.html", {"form": form})


def telegram_connect_prompt(request, lead_id, token):
    conversation = get_object_or_404(
        TelegramConversation.objects.select_related("lead"),
        lead_id=lead_id,
        origin=TelegramConversation.Origin.WEBSITE,
        telegram_link_token=token,
    )
    bot_link = settings.TELEGRAM_BOT_LINK.strip()
    telegram_url = ""
    if bot_link.startswith(("https://t.me/", "http://t.me/")):
        separator = "&" if "?" in bot_link else "?"
        telegram_url = f"{bot_link.rstrip('/')}{separator}start=connect_{token}"
    return render(request, "catalog/telegram_connect.html", {
        "lead": conversation.lead,
        "telegram_url": telegram_url,
        "is_connected": bool(conversation.chat_id),
    })


def password_recovery_request(request):
    form = PasswordRecoveryRequestForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            address = request.META.get("REMOTE_ADDR", "unknown")
            key = "password-recovery-ip:" + hashlib.sha256(address.encode("utf-8")).hexdigest()
            attempts = [stamp for stamp in cache.get(key, []) if stamp > timezone.now().timestamp() - 3600]
            if len(attempts) < 5:
                attempts.append(timezone.now().timestamp())
                cache.set(key, attempts, timeout=3600)
                if settings.DEBUG:
                    User = get_user_model()
                    user = User.objects.filter(
                        email__iexact=form.cleaned_data["email"].strip(),
                        is_active=True,
                        is_staff=False,
                        is_superuser=False,
                    ).exclude(groups__name="manager").distinct().first()
                    if user and user.has_usable_password():
                        now = timezone.now()
                        recent_request = PasswordRecoveryRequest.objects.filter(
                            user=user,
                            status__in=(PasswordRecoveryRequest.Status.PENDING, PasswordRecoveryRequest.Status.ISSUED),
                            created_at__gte=now - timedelta(hours=24),
                        ).first()
                        if not recent_request:
                            PasswordRecoveryRequest.objects.create(user=user)
            return render(request, "catalog/password_recovery_done.html")
    return render(request, "catalog/password_recovery_request.html", {"form": form})


def password_recovery_complete(request):
    return render(request, "catalog/password_recovery_complete.html")


def register(request):
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Аккаунт создан.")
        return redirect("account")
    return render(request, "catalog/register.html", {"form": form})


@login_required
def account(request):
    leads = Lead.objects.filter(user=request.user).select_related("vehicle", "estimate")
    estimates = CostEstimate.objects.filter(user=request.user).select_related("vehicle")[:20]
    return render(request, "catalog/account.html", {"leads": leads, "estimates": estimates})


def is_manager(user):
    return user.is_staff or user.groups.filter(name="manager").exists()


@login_required
@user_passes_test(is_manager)
def manager_dashboard(request):
    recovery_link = ""
    recovery_link_request_id = None
    if request.method == "POST" and request.POST.get("action") == "issue_password_recovery_link":
        if not settings.DEBUG:
            return HttpResponseNotFound()
        request_id = request.POST.get("recovery_request_id", "")
        if not request_id.isdigit():
            return HttpResponseNotFound()
        now = timezone.now()
        recovery_request = get_object_or_404(
            PasswordRecoveryRequest.objects.select_related("user"),
            pk=int(request_id),
            status__in=(PasswordRecoveryRequest.Status.PENDING, PasswordRecoveryRequest.Status.ISSUED),
            created_at__gte=now - timedelta(hours=24),
        )
        target_user = recovery_request.user
        if (
            not target_user.is_active
            or target_user.is_staff
            or target_user.is_superuser
            or target_user.groups.filter(name="manager").exists()
            or not target_user.has_usable_password()
        ):
            return HttpResponseNotFound()

        profile, _ = CustomerProfile.objects.get_or_create(user=target_user)
        profile.password_reset_nonce = secrets.token_urlsafe(32)
        profile.save(update_fields=["password_reset_nonce"])
        uid = urlsafe_base64_encode(force_bytes(target_user.pk))
        token = demo_password_reset_token_generator.make_token(target_user)
        reset_path = reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token})
        public_base_url = getattr(settings, "PUBLIC_BASE_URL", "").rstrip("/")
        recovery_link = f"{public_base_url}{reset_path}" if public_base_url else request.build_absolute_uri(reset_path)
        recovery_link_request_id = recovery_request.pk
        recovery_request.status = PasswordRecoveryRequest.Status.ISSUED
        recovery_request.issued_at = now
        recovery_request.issued_by = request.user
        recovery_request.save(update_fields=["status", "issued_at", "issued_by"])

    leads = Lead.objects.select_related("user", "vehicle", "estimate", "assigned_to", "telegram_conversation").prefetch_related(
        "status_history__changed_by"
    )
    status_filter = request.GET.get("status", "")
    lead_id_filter = request.GET.get("lead_id", "").strip()
    if status_filter == "archived":
        leads = leads.filter(telegram_conversation__is_archived=True)
    elif status_filter in Lead.Status.values:
        leads = leads.filter(status=status_filter)
    if lead_id_filter:
        if lead_id_filter.isdigit() and 0 < int(lead_id_filter) <= 100000:
            leads = leads.filter(pk=int(lead_id_filter))
        else:
            leads = leads.none()
    if not request.user.is_superuser and not request.user.is_staff:
        leads = leads.filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
    conversations = TelegramConversation.objects.filter(is_archived=False).select_related("lead", "lead__assigned_to").prefetch_related("messages")
    if not request.user.is_superuser and not request.user.is_staff:
        conversations = conversations.filter(Q(lead__assigned_to=request.user) | Q(lead__assigned_to__isnull=True))
    telegram_cursor = TelegramMessage.objects.filter(conversation__in=conversations).aggregate(last_id=Max("pk"))["last_id"] or 0
    manager_users = get_user_model().objects.filter(is_active=True).filter(Q(is_staff=True) | Q(groups__name="manager")).distinct().order_by("username")
    recovery_requests = PasswordRecoveryRequest.objects.none()
    if settings.DEBUG:
        recovery_requests = PasswordRecoveryRequest.objects.filter(
            status__in=(PasswordRecoveryRequest.Status.PENDING, PasswordRecoveryRequest.Status.ISSUED),
            created_at__gte=timezone.now() - timedelta(hours=24),
            user__is_active=True,
            user__is_staff=False,
            user__is_superuser=False,
        ).exclude(user__groups__name="manager").select_related("user", "issued_by").distinct()[:25]
    return render(request, "catalog/manager.html", {
        "leads": leads,
        "statuses": Lead.Status.choices,
        "tracking_statuses": Lead.TrackingStatus.choices,
        "status_filter": status_filter,
        "lead_id_filter": lead_id_filter,
        "conversations": conversations,
        "manager_users": manager_users,
        "telegram_cursor": telegram_cursor,
        "recovery_requests": recovery_requests,
        "recovery_link": recovery_link,
        "recovery_link_request_id": recovery_link_request_id,
        "recovery_demo_enabled": settings.DEBUG,
    })


@login_required
@user_passes_test(is_manager)
@require_GET
def manager_telegram_updates(request):
    try:
        cursor = max(0, int(request.GET.get("after", "0")))
    except (TypeError, ValueError):
        return JsonResponse({"error": "invalid_cursor"}, status=400)

    conversations = TelegramConversation.objects.filter(is_archived=False)
    if not request.user.is_superuser and not request.user.is_staff:
        conversations = conversations.filter(Q(lead__assigned_to=request.user) | Q(lead__assigned_to__isnull=True))
    new_messages = list(
        TelegramMessage.objects.filter(conversation__in=conversations, pk__gt=cursor)
        .select_related("conversation")
        .order_by("pk")[:250]
    )
    if not new_messages:
        return JsonResponse({"cursor": cursor, "conversations": []})

    last_id = max(message.pk for message in new_messages)
    changed_ids = {message.conversation_id for message in new_messages}
    changed_conversations = TelegramConversation.objects.filter(pk__in=changed_ids).select_related(
        "lead", "lead__assigned_to"
    ).prefetch_related("messages")
    updates = [
        {
            "id": conversation.pk,
            "html": render_to_string("catalog/telegram_conversation_card.html", {"conversation": conversation}, request=request),
        }
        for conversation in changed_conversations
    ]
    return JsonResponse({"cursor": last_id, "conversations": updates})


@login_required
@user_passes_test(is_manager)
@require_POST
def set_conversation_archive(request, pk):
    conversations = TelegramConversation.objects.select_related("lead")
    if not request.user.is_staff and not request.user.is_superuser:
        conversations = conversations.filter(Q(lead__assigned_to=request.user) | Q(lead__assigned_to__isnull=True))
    conversation = get_object_or_404(conversations, pk=pk)
    action = request.POST.get("action")
    if action not in {"archive", "restore"}:
        messages.error(request, "Неизвестное действие с диалогом.")
    else:
        conversation.is_archived = action == "archive"
        conversation.save(update_fields=["is_archived"])
        messages.success(request, "Диалог перемещён в архив." if conversation.is_archived else "Диалог возвращён из архива.")
    return redirect("manager_dashboard")


@login_required
@user_passes_test(is_manager)
@require_POST
def update_lead_status(request, pk):
    lead_queryset = Lead.objects.select_related("assigned_to")
    if not request.user.is_staff and not request.user.is_superuser:
        lead_queryset = lead_queryset.filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
    with transaction.atomic():
        lead = get_object_or_404(lead_queryset.select_for_update(), pk=pk)
        new_status = request.POST.get("status")
        if new_status not in Lead.Status.values:
            messages.error(request, "Неизвестный статус заявки.")
            return redirect("manager_dashboard")
        old_status = lead.status
        try:
            conversation = lead.telegram_conversation
        except TelegramConversation.DoesNotExist:
            conversation = None
        if new_status == old_status:
            messages.info(request, f"Статус заявки #{lead.pk} не изменился.")
            return redirect("manager_dashboard")
        if new_status == Lead.Status.IN_PROGRESS and lead.assigned_to_id not in (None, request.user.pk) and not request.user.is_staff:
            return HttpResponseForbidden("Заявка назначена другому менеджеру.")
        newly_assigned = new_status == Lead.Status.IN_PROGRESS and lead.assigned_to_id is None
        lead.status = new_status
        if lead.assigned_to_id is None:
            lead.assigned_to = request.user
        lead.save(update_fields=["status", "assigned_to", "updated_at"])
        LeadStatusHistory.objects.create(lead=lead, changed_by=request.user, old_status=old_status, new_status=new_status)
    if newly_assigned:
        notify_assigned_manager(lead)
    if conversation and conversation.chat_id:
        client_updates = {
            Lead.Status.NEW: "Заявка снова открыта. Менеджер продолжит работу и свяжется с вами.",
            Lead.Status.CONTACT: "Заявка принята. Менеджер скоро свяжется с вами.",
            Lead.Status.IN_PROGRESS: "Менеджер подключился к вашей заявке. Напишите ваш вопрос в этот чат.",
            Lead.Status.DONE: "Работа по вашей заявке завершена. Если понадобится помощь, отправьте /start.",
            Lead.Status.CANCELLED: "Заявка отменена. Если захотите обратиться снова, отправьте /start.",
        }
        next_stage = conversation.stage
        if new_status == Lead.Status.IN_PROGRESS:
            next_stage = TelegramConversation.Stage.MANAGER
        elif new_status in (Lead.Status.DONE, Lead.Status.CANCELLED):
            next_stage = TelegramConversation.Stage.CLOSED
        elif new_status in (Lead.Status.NEW, Lead.Status.CONTACT) and conversation.stage in (
            TelegramConversation.Stage.MANAGER,
            TelegramConversation.Stage.CLOSED,
        ):
            next_stage = TelegramConversation.Stage.WAITING
        if next_stage != conversation.stage:
            conversation.stage = next_stage
            conversation.save(update_fields=["stage", "updated_at"])
        if new_status in client_updates:
            send_to_conversation(conversation, client_updates[new_status])
    messages.success(request, f"Статус заявки #{lead.pk} обновлён.")
    return redirect("manager_dashboard")


@login_required
@user_passes_test(is_manager)
@require_POST
def update_lead_tracking_status(request, pk):
    lead_queryset = Lead.objects.all()
    if not request.user.is_staff and not request.user.is_superuser:
        lead_queryset = lead_queryset.filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
    lead = get_object_or_404(lead_queryset, pk=pk)
    tracking_status = request.POST.get("tracking_status")
    if tracking_status not in Lead.TrackingStatus.values:
        messages.error(request, "Неизвестный статус отслеживания автомобиля.")
    else:
        lead.tracking_status = tracking_status
        lead.save(update_fields=["tracking_status", "updated_at"])
        messages.success(request, f"Статус автомобиля в заявке #{lead.pk} обновлён.")
    return redirect("manager_dashboard")


@login_required
@user_passes_test(is_manager)
@require_POST
def assign_lead_manager(request, pk):
    lead_queryset = Lead.objects.all()
    if not request.user.is_staff and not request.user.is_superuser:
        lead_queryset = lead_queryset.filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
    lead = get_object_or_404(lead_queryset, pk=pk)
    manager_id = request.POST.get("manager_id", "")
    if manager_id:
        manager = get_object_or_404(get_user_model().objects.filter(is_active=True).filter(Q(is_staff=True) | Q(groups__name="manager")).distinct(), pk=manager_id)
    else:
        if not request.user.is_staff and not request.user.is_superuser:
            return HttpResponseForbidden("Менеджер может передать заявку только другому ответственному.")
        manager = None
    if lead.assigned_to_id == (manager.pk if manager else None):
        messages.info(request, f"Ответственный по заявке #{lead.pk} не изменился.")
        return redirect("manager_dashboard")
    lead.assigned_to = manager
    lead.save(update_fields=["assigned_to", "updated_at"])
    if manager:
        notify_assigned_manager(lead)
    messages.success(request, f"Ответственный по заявке #{lead.pk} обновлён.")
    return redirect("manager_dashboard")


@login_required
@user_passes_test(is_manager)
@require_POST
def telegram_manager_reply(request, pk):
    conversations = TelegramConversation.objects.select_related("lead", "lead__assigned_to")
    if not request.user.is_staff and not request.user.is_superuser:
        conversations = conversations.filter(lead__assigned_to=request.user)
    conversation = get_object_or_404(conversations, pk=pk)
    if not conversation.chat_id:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": "Это обращение с сайта. Свяжитесь с клиентом по указанному контакту."}, status=400)
        messages.error(request, "Это обращение с сайта. Свяжитесь с клиентом по указанному контакту.")
        return redirect("manager_dashboard")
    text = request.POST.get("text", "").strip()
    photo = request.FILES.get("photo")
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if not text and not photo:
        if is_ajax:
            return JsonResponse({"ok": False, "error": "Введите сообщение или выберите фото."}, status=400)
        messages.error(request, "Введите сообщение или выберите фото.")
        return redirect("manager_dashboard")
    if photo:
        valid_photo = photo.size <= 10 * 1024 * 1024 and photo.content_type in {"image/jpeg", "image/png"}
        if valid_photo:
            try:
                photo_image = Image.open(photo)
                valid_photo = photo_image.format in {"JPEG", "PNG"}
                photo.content_type = "image/jpeg" if photo_image.format == "JPEG" else "image/png"
                photo_image.verify()
            except (UnidentifiedImageError, OSError, ValueError):
                valid_photo = False
            finally:
                photo.seek(0)
        if not valid_photo:
            error = "Выберите настоящее изображение JPG или PNG размером до 10 МБ."
            if is_ajax:
                return JsonResponse({"ok": False, "error": error}, status=400)
            messages.error(request, error)
            return redirect("manager_dashboard")
    if conversation.stage != TelegramConversation.Stage.MANAGER:
        if is_ajax:
            return JsonResponse({"ok": False, "error": "Диалог сейчас не находится в режиме ответа менеджера."}, status=409)
        messages.error(request, "Диалог сейчас не находится в режиме ответа менеджера.")
        return redirect("manager_dashboard")

    sent = send_photo_to_conversation(conversation, photo, text[:1024]) if photo else send_to_conversation(conversation, text[:4000])
    if is_ajax:
        conversation.refresh_from_db()
        html = render_to_string("catalog/telegram_conversation_card.html", {"conversation": conversation}, request=request)
        return JsonResponse({"ok": sent, "id": conversation.pk, "html": html})
    if sent:
        messages.success(request, "Сообщение отправлено клиенту.")
    else:
        messages.error(request, "Telegram не доставил сообщение. Ошибка сохранена в диалоге.")
    return redirect("manager_dashboard")


@csrf_exempt
def telegram_webhook(request, secret):
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_WEBHOOK_SECRET:
        return HttpResponseNotFound()
    if secret != settings.TELEGRAM_WEBHOOK_SECRET:
        return HttpResponseForbidden()
    if request.method != "POST":
        return HttpResponse(status=405)
    supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if supplied_secret != settings.TELEGRAM_WEBHOOK_SECRET:
        return HttpResponseForbidden()
    try:
        update = json.loads(request.body.decode("utf-8"))
        process_update(update)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        logger.exception("Invalid Telegram webhook payload")
        return HttpResponse(status=400)
    except TelegramUpdateInProgress:
        return HttpResponse(status=503)
    except Exception:
        logger.exception("Telegram update processing failed")
        return HttpResponse(status=500)
    return HttpResponse("ok")
