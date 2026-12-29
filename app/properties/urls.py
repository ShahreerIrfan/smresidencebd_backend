from django.urls import path

from . import views

app_name = "properties"

urlpatterns = [
    path("", views.PublicRoomListView.as_view(), name="room-list"),
    path("<int:pk>/", views.PublicRoomDetailView.as_view(), name="room-detail"),
]
