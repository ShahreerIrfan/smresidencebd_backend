from django.utils import timezone
from rest_framework import status
from rest_framework.generics import (
    ListAPIView,
    ListCreateAPIView,
    RetrieveAPIView,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from app.accounts.permissions import IsCustomer

from . import services
from .models import (
    NoticeRead,
    Payment,
    RentalApplication,
    ServiceRequest,
)
from .pagination import DefaultPagination
from .serializers import (
    NoticeSerializer,
    PaymentSerializer,
    RentalApplicationSerializer,
    RentChargeSerializer,
    RentSummarySerializer,
    ServiceRequestSerializer,
    TenancySerializer,
)

# Every view here is scoped to request.user: a resident can never reach
# another resident's rows, so a wrong id is a 404, not a 403.


def _user_payload(user, request):
    avatar = user.avatar.url if user.avatar else None
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "avatar": request.build_absolute_uri(avatar) if avatar else None,
    }


class DashboardView(APIView):
    permission_classes = [IsCustomer]
    def get(self, request):
        data = services.dashboard(request.user)
        ctx = {"request": request}
        tenancy = data["tenancy"]
        return Response(
            {
                "user": _user_payload(request.user, request),
                "tenancy": TenancySerializer(tenancy, context=ctx).data if tenancy else None,
                "rent": RentSummarySerializer(data["rent"]).data if data["rent"] else None,
                "notices": NoticeSerializer(data["notices"], many=True).data,
                "unread_notice_count": data["unread_notice_count"],
            }
        )


class TenancyView(APIView):
    permission_classes = [IsCustomer]
    def get(self, request):
        tenancy = services.active_tenancy(request.user)
        if not tenancy:
            return Response({"detail": "No active tenancy."}, status=status.HTTP_404_NOT_FOUND)
        return Response(TenancySerializer(tenancy, context={"request": request}).data)


class ChargeListView(ListAPIView):
    permission_classes = [IsCustomer]
    serializer_class = RentChargeSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        return services.charges_with_paid().filter(
            tenancy__resident=self.request.user
        ).order_by("-period")


class PaymentListView(ListAPIView):
    permission_classes = [IsCustomer]
    serializer_class = PaymentSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        return Payment.objects.select_related("charge").filter(
            charge__tenancy__resident=self.request.user
        )


class ServiceRequestListCreateView(ListCreateAPIView):
    permission_classes = [IsCustomer]
    serializer_class = ServiceRequestSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        return ServiceRequest.objects.filter(resident=self.request.user)

    def perform_create(self, serializer):
        tenancy = services.active_tenancy(self.request.user)
        serializer.save(resident=self.request.user, tenancy=tenancy)

    def create(self, request, *args, **kwargs):
        if not services.active_tenancy(request.user):
            return Response(
                {"detail": "You need an active tenancy to submit a request."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().create(request, *args, **kwargs)


class ServiceRequestDetailView(RetrieveAPIView):
    permission_classes = [IsCustomer]
    serializer_class = ServiceRequestSerializer

    def get_queryset(self):
        return ServiceRequest.objects.filter(resident=self.request.user)


class NoticeListView(ListAPIView):
    permission_classes = [IsCustomer]
    serializer_class = NoticeSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        return services.notices_for(self.request.user)


class NoticeReadView(APIView):
    permission_classes = [IsCustomer]
    def post(self, request, pk):
        notice = services.notices_for(request.user).filter(pk=pk).first()
        if notice is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        NoticeRead.objects.get_or_create(notice_id=notice.pk, user=request.user)
        return Response({"detail": "Marked as read.", "read_at": timezone.now()})


class ApplicationListCreateView(ListCreateAPIView):
    permission_classes = [IsCustomer]
    serializer_class = RentalApplicationSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        return RentalApplication.objects.filter(applicant=self.request.user)

    def perform_create(self, serializer):
        serializer.save(applicant=self.request.user)
