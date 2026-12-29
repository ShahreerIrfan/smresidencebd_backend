from django.urls import path

from . import views

app_name = "properties"

urlpatterns = [
    path("", views.PublicOfferListView.as_view(), name="offer-list"),
    path("<slug:kind>/<int:pk>/", views.PublicOfferDetailView.as_view(), name="offer-detail"),
]
