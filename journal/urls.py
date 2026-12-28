"""Маршруты приложения журнала замеров."""
from django.urls import path

from . import views

urlpatterns = [
    path("", views.journal_list, name="journal"),
    path("login/", views.AppLoginView.as_view(), name="login"),
    path("logout/", views.AppLogoutView.as_view(), name="logout"),

    path("measurement/new/", views.measurement_create, name="measurement_create"),
    path("measurement/<int:pk>/", views.measurement_detail, name="measurement_detail"),
    path("measurement/<int:pk>/edit/", views.measurement_edit, name="measurement_edit"),
    path("measurement/<int:pk>/delete/", views.measurement_delete, name="measurement_delete"),

    path("charts/", views.charts, name="charts"),
    path("charts/image/", views.chart_image, name="chart_image"),
    path("reports/", views.reports, name="reports"),
    path("reports/xlsx/", views.report_xlsx, name="report_xlsx"),

    path("history/", views.history, name="history"),
    path("history/<int:pk>/", views.history_detail, name="history_detail"),
    path("checks/", views.checks, name="checks"),
    path("checks/run/", views.run_check, name="run_check"),

    path("places/", views.places, name="places"),
    path("places/new/", views.place_create, name="place_create"),
    path("places/<int:pk>/edit/", views.place_edit, name="place_edit"),
    path("places/limits/new/", views.limit_create, name="limit_create"),
]
