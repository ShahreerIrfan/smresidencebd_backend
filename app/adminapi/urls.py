from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import accounts_views, ops_views, views

router = DefaultRouter()
router.register("amenities", views.AmenityViewSet, basename="admin-amenity")
router.register("buildings", views.BuildingViewSet, basename="admin-building")
router.register("flats", views.FlatViewSet, basename="admin-flat")
router.register("rooms", views.RoomViewSet, basename="admin-room")
router.register("seats", views.SeatViewSet, basename="admin-seat")
router.register("applications", ops_views.ApplicationViewSet, basename="admin-application")
router.register("tenancies", ops_views.TenancyViewSet, basename="admin-tenancy")
router.register("residents", ops_views.ResidentViewSet, basename="admin-resident")
router.register("charges", ops_views.ChargeViewSet, basename="admin-charge")
router.register("payments", ops_views.PaymentViewSet, basename="admin-payment")
router.register("notices", ops_views.NoticeViewSet, basename="admin-notice")
router.register("service-requests", ops_views.ServiceRequestViewSet, basename="admin-request")
router.register("entries", accounts_views.LedgerEntryViewSet, basename="admin-entry")
router.register("photos", views.PhotoViewSet, basename="admin-photo")

urlpatterns = [
    path("overview/", views.OverviewView.as_view(), name="admin-overview"),
    path("finance/", accounts_views.FinanceView.as_view(), name="admin-finance"),
    path("occupancy/", views.OccupancyView.as_view(), name="admin-occupancy"),
    path("meals/hostels/", ops_views.MealHostelListView.as_view(), name="admin-meal-hostels"),
    path(
        "meals/hostels/<int:hostel_id>/",
        ops_views.MealSheetView.as_view(),
        name="admin-meal-sheet",
    ),
    path("", include(router.urls)),
]
