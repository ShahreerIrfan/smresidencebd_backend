from django.urls import path

from . import views

app_name = "rentals"

urlpatterns = [
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("tenancy/", views.TenancyView.as_view(), name="tenancy"),
    path("charges/", views.ChargeListView.as_view(), name="charges"),
    path("payments/", views.PaymentListCreateView.as_view(), name="payments"),
    path(
        "service-requests/",
        views.ServiceRequestListCreateView.as_view(),
        name="service-requests",
    ),
    path(
        "service-requests/<int:pk>/",
        views.ServiceRequestDetailView.as_view(),
        name="service-request-detail",
    ),
    path("notices/", views.NoticeListView.as_view(), name="notices"),
    path("notices/<int:pk>/read/", views.NoticeReadView.as_view(), name="notice-read"),
    path("applications/", views.ApplicationListCreateView.as_view(), name="applications"),
    path("meals/", views.CustomerMealView.as_view(), name="meals"),
]
