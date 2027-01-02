import calendar
from datetime import date, timedelta

from django.utils import timezone
from rest_framework import serializers, status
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
    HostelMealMonth,
    MealEntry,
    NoticeRead,
    Payment,
    RentalApplication,
    ServiceRequest,
)
from .pagination import DefaultPagination
from .serializers import (
    NoticeSerializer,
    PaymentCreateSerializer,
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
        tenancy = services.active_tenancy(self.request.user)
        if tenancy:
            services.ensure_current_charge(tenancy)
        return services.charges_with_paid().filter(
            tenancy__resident=self.request.user
        ).order_by("-period")


class PaymentListCreateView(ListCreateAPIView):
    permission_classes = [IsCustomer]
    pagination_class = DefaultPagination

    def get_serializer_class(self):
        return PaymentCreateSerializer if self.request.method == "POST" else PaymentSerializer

    def get_queryset(self):
        return Payment.objects.select_related("charge").filter(
            charge__tenancy__resident=self.request.user
        )

    def create(self, request, *args, **kwargs):
        ser = PaymentCreateSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        payment = Payment.objects.create(
            charge=d["charge"],
            amount=d["amount"],
            method=d["method"],
            transaction_id=d["transaction_id"],
            note=d["note"].strip(),
            status=Payment.Status.PENDING,
            recorded_by=request.user,
        )
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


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


class CustomerMealView(APIView):
    """Seat-only resident meal management with a 10:00 PM cutoff for tomorrow."""

    permission_classes = [IsCustomer]

    def _parse_month(self, raw: str | None) -> date:
        if not raw:
            today = timezone.localdate()
            return date(today.year, today.month, 1)
        try:
            year, mon = (int(x) for x in str(raw).split("-"))
            return date(year, mon, 1)
        except (TypeError, ValueError):
            raise serializers.ValidationError({"month": "Use YYYY-MM."})

    def _build_payload(self, user, tenancy, month_start: date) -> dict:
        now = timezone.localtime()
        today = now.date()
        tomorrow = today + timedelta(days=1)
        can_edit_tomorrow = now.hour < 22
        min_editable = today + timedelta(days=1 if can_edit_tomorrow else 2)

        hostel = tenancy.seat.room.unit
        days_in_month = calendar.monthrange(month_start.year, month_start.month)[1]
        dates = [
            date(month_start.year, month_start.month, d).isoformat()
            for d in range(1, days_in_month + 1)
        ]
        rate = HostelMealMonth.objects.filter(hostel=hostel, month=month_start).first()
        entries_qs = MealEntry.objects.filter(
            hostel=hostel,
            resident=user,
            date__year=month_start.year,
            date__month=month_start.month,
        )
        entries = {e.date.isoformat(): e.count for e in entries_qs}
        return {
            "eligible": True,
            "hostel_name": hostel.hostel_name or f"ফ্ল্যাট {hostel.unit_number}",
            "building_name": hostel.building.name,
            "seat_label": f"রুম {tenancy.seat.room.room_number} · সিট {tenancy.seat.seat_number}",
            "month": month_start.strftime("%Y-%m"),
            "meal_price": str(rate.meal_price) if rate else "0.00",
            "today": today.isoformat(),
            "tomorrow": tomorrow.isoformat(),
            "can_edit_tomorrow": can_edit_tomorrow,
            "min_editable_date": min_editable.isoformat(),
            "cutoff_hour": 22,
            "dates": dates,
            "entries": entries,
        }

    def get(self, request):
        tenancy = services.active_tenancy(request.user)
        if tenancy is None or tenancy.seat_id is None:
            return Response({"eligible": False})
        month_start = self._parse_month(request.query_params.get("month"))
        return Response(self._build_payload(request.user, tenancy, month_start))

    def patch(self, request):
        tenancy = services.active_tenancy(request.user)
        if tenancy is None or tenancy.seat_id is None:
            return Response(
                {"detail": "Only seat residents can manage meals."},
                status=status.HTTP_403_FORBIDDEN,
            )

        now = timezone.localtime()
        today = now.date()
        min_editable = today + timedelta(days=1 if now.hour < 22 else 2)

        try:
            entry_date = date.fromisoformat(str(request.data["date"]))
        except (KeyError, TypeError, ValueError):
            raise serializers.ValidationError({"date": "Valid YYYY-MM-DD date is required."})

        if entry_date < min_editable:
            if entry_date == today + timedelta(days=1):
                raise serializers.ValidationError(
                    {"date": "আগামীকালের মিল আজ রাত ১০:০০টার মধ্যে নির্ধারণ করতে হবে।"}
                )
            raise serializers.ValidationError(
                {"date": "অতীত বা নির্ধারিত সময় পেরিয়ে যাওয়া তারিখের মিল পরিবর্তন করা যাবে না।"}
            )

        raw_count = request.data.get("count")
        hostel = tenancy.seat.room.unit
        if raw_count is None or raw_count == "":
            MealEntry.objects.filter(
                hostel=hostel, resident=request.user, date=entry_date
            ).delete()
        else:
            try:
                count = int(raw_count)
                if count < 0 or count > 10:
                    raise ValueError
            except (TypeError, ValueError):
                raise serializers.ValidationError({"count": "মিল সংখ্যা ০ থেকে ১০ এর মধ্যে হতে হবে।"})
            MealEntry.objects.update_or_create(
                hostel=hostel,
                resident=request.user,
                date=entry_date,
                defaults={"count": count},
            )

        month_start = self._parse_month(
            request.data.get("month") or entry_date.strftime("%Y-%m")
        )
        return Response(self._build_payload(request.user, tenancy, month_start))
