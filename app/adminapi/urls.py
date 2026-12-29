from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("amenities", views.AmenityViewSet, basename="admin-amenity")
router.register("buildings", views.BuildingViewSet, basename="admin-building")
router.register("flats", views.FlatViewSet, basename="admin-flat")
router.register("rooms", views.RoomViewSet, basename="admin-room")
router.register("seats", views.SeatViewSet, basename="admin-seat")
router.register("photos", views.PhotoViewSet, basename="admin-photo")

urlpatterns = [
    path("overview/", views.OverviewView.as_view(), name="admin-overview"),
    path("", include(router.urls)),
]
