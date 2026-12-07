from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.conf import settings
from django.conf.urls.static import static

from catalog import views
from catalog.forms import DemoSetPasswordForm, EmailAuthenticationForm
from catalog.password_reset import demo_password_reset_token_generator

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("catalog/", views.catalog, name="catalog"),
    path("vehicle/<int:pk>/", views.vehicle_detail, name="vehicle_detail"),
    path("vehicle/<int:pk>/request/", views.request_vehicle, name="request_vehicle"),
    path("calculator/", views.calculate, name="calculator"),
    path("contacts/", views.contacts, name="contacts"),
    path("telegram/connect/<int:lead_id>/<str:token>/", views.telegram_connect_prompt, name="telegram_connect_prompt"),
    path("register/", views.register, name="register"),
    path("login/", auth_views.LoginView.as_view(
        template_name="catalog/login.html",
        authentication_form=EmailAuthenticationForm,
        redirect_authenticated_user=True,
    ), name="login"),
    path("password-reset/", views.password_recovery_request, name="password_reset_request"),
    path("password-reset/confirm/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="catalog/password_reset_confirm.html",
        token_generator=demo_password_reset_token_generator,
        form_class=DemoSetPasswordForm,
        success_url=reverse_lazy("password_reset_complete"),
    ), name="password_reset_confirm"),
    path("password-reset/complete/", views.password_recovery_complete, name="password_reset_complete"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("account/", views.account, name="account"),
    path("manager/", views.manager_dashboard, name="manager_dashboard"),
    path("manager/telegram/updates/", views.manager_telegram_updates, name="manager_telegram_updates"),
    path("manager/telegram/<int:pk>/archive/", views.set_conversation_archive, name="set_conversation_archive"),
    path("manager/lead/<int:pk>/status/", views.update_lead_status, name="update_lead_status"),
    path("manager/lead/<int:pk>/tracking-status/", views.update_lead_tracking_status, name="update_lead_tracking_status"),
    path("manager/telegram/<int:pk>/reply/", views.telegram_manager_reply, name="telegram_manager_reply"),
    path("manager/leads/<int:pk>/assign/", views.assign_lead_manager, name="assign_lead_manager"),
    path("telegram/webhook/<str:secret>/", views.telegram_webhook, name="telegram_webhook"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
