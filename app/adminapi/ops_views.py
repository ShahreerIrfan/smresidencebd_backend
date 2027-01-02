import calendar
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, DecimalField, Exists, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import mixins, serializers, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from app.properties.models import FlatType, Unit
from app.rentals import services
from app.rentals.models import (
    HostelMealMonth,
    MealEntry,
    Notice,
    Payment,
    RentalApplication,
    RentCharge,
    ServiceRequest,
    Tenancy,
)
from app.rentals.pagination import DefaultPagination

from .ops_serializers import (
    ApplicationSerializer,
    ChargeSerializer,
    NoticeSerializer,
    PaymentSerializer,
    ResidentSerializer,
    ServiceRequestSerializer,
    TargetInput,
    TenancyCreateSerializer,
    TenancyDetailSerializer,
    TenancyEditSerializer,
    TenancySerializer,
    get_target,
)
from .permissions import IsAdminRole

User = get_user_model()


def bad_request(exc):
    return Response({"detail": "; ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)


class OpsViewSet(GenericViewSet):
    permission_classes = [IsAdminRole]
    pagination_class = DefaultPagination
    filter_params: dict = {}

    def filter_queryset(self, queryset):
        for param, lookup in self.filter_params.items():
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{lookup: value})
        return super().filter_queryset(queryset)


def people_filter(prefix, q):
    return (
        Q(**{f"{prefix}full_name__icontains": q})
        | Q(**{f"{prefix}email__icontains": q})
        | Q(**{f"{prefix}mobile__icontains": q})
    )


class ApplicationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OpsViewSet):
    queryset = RentalApplication.objects.select_related(
        "applicant",
        "flat__building",
        "room__unit__building",
        "seat__room__unit__building",
    )
    serializer_class = ApplicationSerializer
    filter_params = {"status": "status"}

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        app = self.get_object()
        raw = request.data.get("target")
        if raw:  # the applicant only gave a preference; the admin picks the place
            t = TargetInput(data=raw)
            t.is_valid(raise_exception=True)
            target = get_target(t.validated_data["kind"], t.validated_data["id"])
            app.flat = app.room = app.seat = None
            setattr(app, t.validated_data["kind"], target)
            app.save()
        try:
            services.approve_application(app, request.user)
        except DjangoValidationError as exc:
            return bad_request(exc)
        return Response(self.get_serializer(app).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        app = self.get_object()
        if app.status != RentalApplication.Status.SUBMITTED:
            return Response({"detail": "Only submitted applications can be rejected."}, status=400)
        app.status = RentalApplication.Status.REJECTED
        app.admin_note = str(request.data.get("admin_note", ""))[:2000]
        app.reviewed_by = request.user
        app.reviewed_at = timezone.now()
        app.save()
        return Response(self.get_serializer(app).data)


class TenancyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    OpsViewSet,
):
    serializer_class = TenancySerializer
    filter_params = {"status": "status"}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        money_field = DecimalField(max_digits=12, decimal_places=2)
        charged_sq = (
            RentCharge.objects.filter(tenancy_id=OuterRef("pk"))
            .values("tenancy_id")
            .annotate(total=Sum("amount"))
            .values("total")[:1]
        )
        paid_sq = (
            Payment.objects.filter(
                charge__tenancy_id=OuterRef("pk"),
                status=Payment.Status.CONFIRMED,
            )
            .values("charge__tenancy_id")
            .annotate(total=Sum("amount"))
            .values("total")[:1]
        )
        return (
            Tenancy.objects.select_related(
                "resident__customer_profile",
                "flat__building",
                "room__unit__building",
                "seat__room__unit__building",
            )
            .annotate(
                _charged=Coalesce(Subquery(charged_sq, output_field=money_field), Value(Decimal("0.00"))),
                _paid=Coalesce(Subquery(paid_sq, output_field=money_field), Value(Decimal("0.00"))),
            )
            .annotate(due_amount=F("_charged") - F("_paid"))
        )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return TenancyDetailSerializer
        return TenancySerializer

    def filter_queryset(self, queryset):
        q = self.request.query_params.get("q")
        if q:
            queryset = queryset.filter(people_filter("resident__", q))
        kind = self.request.query_params.get("kind")
        if kind == "seat":
            queryset = queryset.filter(seat__isnull=False)
        elif kind == "room":
            queryset = queryset.filter(room__isnull=False)
        elif kind == "flat":
            queryset = queryset.filter(flat__isnull=False)
        building = self.request.query_params.get("building")
        if building:
            queryset = queryset.filter(
                Q(flat__building_id=building)
                | Q(room__unit__building_id=building)
                | Q(seat__room__unit__building_id=building)
            )
        due = self.request.query_params.get("due")
        if due in ("1", "true", "yes"):
            queryset = queryset.filter(due_amount__gt=0)
        return super().filter_queryset(queryset)

    def create(self, request, *args, **kwargs):
        ser = TenancyCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        target = get_target(d["target"]["kind"], d["target"]["id"])
        try:
            tenancy = services.create_tenancy(
                d["resident"], target,
                start_date=d.get("start_date"),
                monthly_rent=d.get("monthly_rent"),
                security_deposit=d["security_deposit"],
                due_day=d["due_day"],
                advance_months=d["advance_months"],
            )
        except DjangoValidationError as exc:
            return bad_request(exc)
        return Response(TenancySerializer(tenancy).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        tenancy = self.get_object()
        ser = TenancyEditSerializer(tenancy, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(TenancySerializer(tenancy).data)

    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        tenancy = self.get_object()
        if tenancy.status == Tenancy.Status.ENDED:
            return Response({"detail": "This tenancy has already ended."}, status=400)
        raw = request.data.get("end_date")
        try:
            end = date.fromisoformat(raw) if raw else timezone.localdate()
        except ValueError:
            raise serializers.ValidationError({"end_date": "Use YYYY-MM-DD."})
        if end < tenancy.start_date:
            raise serializers.ValidationError({"end_date": "End date is before the start date."})
        tenancy.status = Tenancy.Status.ENDED
        tenancy.end_date = end
        tenancy.save()
        return Response(TenancySerializer(tenancy).data)

    @action(detail=True, methods=["post"], url_path="apply-advance")
    def apply_advance(self, request, pk=None):
        tenancy = self.get_object()
        month = request.data.get("month") or timezone.localdate().strftime("%Y-%m")
        try:
            year, mon = (int(x) for x in str(month).split("-"))
            period = date(year, mon, 1)
        except ValueError:
            raise serializers.ValidationError({"month": "Use YYYY-MM."})
        try:
            services.apply_advance_for_month(tenancy, period)
        except DjangoValidationError as e:
            raise serializers.ValidationError({"detail": e.messages[0]})
        return Response(self.get_serializer(self.get_queryset().get(pk=tenancy.pk)).data)


class ResidentViewSet(mixins.ListModelMixin, OpsViewSet):
    serializer_class = ResidentSerializer

    def get_queryset(self):
        active = Tenancy.objects.filter(resident=OuterRef("pk"), status=Tenancy.Status.ACTIVE)
        qs = (
            User.objects.filter(role="CUSTOMER", is_active=True)
            .select_related("customer_profile")
            .annotate(has_active_tenancy=Exists(active))
            .order_by("full_name", "email")
        )
        q = self.request.query_params.get("q")
        if q:
            qs = qs.filter(people_filter("", q))
        if self.request.query_params.get("free"):
            qs = qs.filter(has_active_tenancy=False)
        return qs

    @action(detail=True)
    def dues(self, request, pk=None):
        """Unpaid bills of one customer, creating this month's bill if it is missing."""
        resident = self.get_object()
        tenancy = services.active_tenancy(resident)
        if tenancy:
            services.ensure_current_charge(tenancy)
        charges = (
            services.charges_with_paid(
                RentCharge.objects.filter(tenancy__resident=resident).select_related(
                    "tenancy__resident", "tenancy__flat", "tenancy__room", "tenancy__seat"
                )
            )
            .filter(amount__gt=F("paid_total"))
            .order_by("-period")
        )
        pending = Payment.objects.filter(
            charge__tenancy__resident=resident, status=Payment.Status.PENDING
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
        return Response(
            {
                "current_period": services.month_start(timezone.localdate()),
                "pending_amount": f"{pending:.2f}",
                "charges": ChargeSerializer(charges, many=True).data,
            }
        )


class ChargeViewSet(mixins.ListModelMixin, OpsViewSet):
    serializer_class = ChargeSerializer
    filter_params = {"tenancy": "tenancy_id"}

    def get_queryset(self):
        qs = services.charges_with_paid(
            RentCharge.objects.select_related(
                "tenancy__resident", "tenancy__flat", "tenancy__room", "tenancy__seat"
            )
        )
        month = self.request.query_params.get("month")
        if month:
            try:
                year, mon = (int(x) for x in month.split("-"))
                qs = qs.filter(period=date(year, mon, 1))
            except ValueError:
                qs = qs.none()
        return qs.order_by("-period", "tenancy__resident__full_name")

    @action(detail=False, methods=["post"])
    def generate(self, request):
        month = request.data.get("month") or timezone.localdate().strftime("%Y-%m")
        try:
            year, mon = (int(x) for x in str(month).split("-"))
            period = date(year, mon, 1)
        except ValueError:
            raise serializers.ValidationError({"month": "Use YYYY-MM."})
        created = services.generate_charges(period)
        return Response({"month": period.strftime("%Y-%m"), "created": created})


class MealHostelListView(APIView):
    """List all HOSTEL flats for the admin Meal Management module."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        hostels = (
            Unit.objects.filter(flat_type=FlatType.HOSTEL)
            .select_related("building")
            .annotate(
                room_count=Count("rooms", distinct=True),
                seat_count=Count("rooms__seats", distinct=True),
                occupied_seats=Count(
                    "rooms__seats__tenancies",
                    filter=Q(rooms__seats__tenancies__status=Tenancy.Status.ACTIVE),
                    distinct=True,
                ),
            )
            .order_by("building__name", "floor", "unit_number")
        )
        data = [
            {
                "id": u.pk,
                "hostel_name": u.hostel_name,
                "unit_number": u.unit_number,
                "block": u.block,
                "floor": u.floor,
                "status": u.status,
                "building_id": u.building_id,
                "building_name": u.building.name,
                "area": u.building.area,
                "room_count": u.room_count,
                "seat_count": u.seat_count,
                "occupied_seats": u.occupied_seats,
            }
            for u in hostels
        ]
        return Response(data)


def _parse_month(raw: str | None) -> date:
    if not raw:
        today = timezone.localdate()
        return date(today.year, today.month, 1)
    try:
        year, mon = (int(x) for x in str(raw).split("-"))
        return date(year, mon, 1)
    except (TypeError, ValueError):
        raise serializers.ValidationError({"month": "Use YYYY-MM."})


class MealSheetView(APIView):
    """Monthly Excel-style meal sheet for a single HOSTEL flat."""

    permission_classes = [IsAdminRole]

    def _get_hostel(self, hostel_id: int) -> Unit:
        hostel = (
            Unit.objects.select_related("building")
            .filter(pk=hostel_id, flat_type=FlatType.HOSTEL)
            .first()
        )
        if hostel is None:
            raise serializers.ValidationError({"hostel": "Hostel not found."})
        return hostel

    def _build_payload(self, hostel: Unit, month_start: date) -> dict:
        days_in_month = calendar.monthrange(month_start.year, month_start.month)[1]
        dates = [
            date(month_start.year, month_start.month, d).isoformat()
            for d in range(1, days_in_month + 1)
        ]
        rate = HostelMealMonth.objects.filter(hostel=hostel, month=month_start).first()
        meal_price = str(rate.meal_price) if rate else "0.00"

        active_tenancies = (
            Tenancy.objects.filter(
                status=Tenancy.Status.ACTIVE,
                seat__room__unit=hostel,
            )
            .select_related("resident", "seat__room")
            .order_by("seat__room__room_number", "seat__seat_number", "resident__full_name")
        )
        members_by_id: dict[int, dict] = {}
        for t in active_tenancies:
            u = t.resident
            members_by_id[u.pk] = {
                "id": u.pk,
                "name": u.full_name or u.email,
                "mobile": u.mobile,
                "seat_label": f"রুম {t.seat.room.room_number} · সিট {t.seat.seat_number}",
            }

        qs_entries = MealEntry.objects.filter(
            hostel=hostel,
            date__year=month_start.year,
            date__month=month_start.month,
        ).select_related("resident")
        entries: dict[str, dict[str, int]] = {}
        for e in qs_entries:
            if e.resident_id not in members_by_id:
                u = e.resident
                members_by_id[u.pk] = {
                    "id": u.pk,
                    "name": u.full_name or u.email,
                    "mobile": u.mobile,
                    "seat_label": "",
                }
            entries.setdefault(str(e.resident_id), {})[e.date.isoformat()] = e.count

        return {
            "hostel": {
                "id": hostel.pk,
                "hostel_name": hostel.hostel_name,
                "unit_number": hostel.unit_number,
                "block": hostel.block,
                "floor": hostel.floor,
                "building_id": hostel.building_id,
                "building_name": hostel.building.name,
                "area": hostel.building.area,
            },
            "month": month_start.strftime("%Y-%m"),
            "meal_price": meal_price,
            "members": list(members_by_id.values()),
            "dates": dates,
            "entries": entries,
        }

    def get(self, request, hostel_id: int):
        hostel = self._get_hostel(hostel_id)
        month_start = _parse_month(request.query_params.get("month"))
        return Response(self._build_payload(hostel, month_start))

    def patch(self, request, hostel_id: int):
        from django.db import transaction

        hostel = self._get_hostel(hostel_id)
        month_start = _parse_month(request.data.get("month"))

        with transaction.atomic():
            if "meal_price" in request.data:
                try:
                    price = Decimal(str(request.data["meal_price"]))
                    if price < 0:
                        raise ValueError
                except (InvalidOperation, ValueError):
                    raise serializers.ValidationError({"meal_price": "Enter a valid non-negative price."})
                HostelMealMonth.objects.update_or_create(
                    hostel=hostel,
                    month=month_start,
                    defaults={"meal_price": price},
                )

            raw_entries = request.data.get("entries") or []
            if not isinstance(raw_entries, list):
                raise serializers.ValidationError({"entries": "Must be a list."})
            for item in raw_entries:
                try:
                    resident_id = int(item["resident_id"])
                    entry_date = date.fromisoformat(str(item["date"]))
                    raw_count = item.get("count")
                except (KeyError, TypeError, ValueError):
                    raise serializers.ValidationError({"entries": "Invalid entry item."})

                if raw_count is None or raw_count == "":
                    MealEntry.objects.filter(
                        hostel=hostel, resident_id=resident_id, date=entry_date
                    ).delete()
                else:
                    try:
                        count = int(raw_count)
                        if count < 0 or count > 20:
                            raise ValueError
                    except (TypeError, ValueError):
                        raise serializers.ValidationError({"entries": "Meal count must be 0–20."})
                    MealEntry.objects.update_or_create(
                        hostel=hostel,
                        resident_id=resident_id,
                        date=entry_date,
                        defaults={"count": count},
                    )

        return Response(self._build_payload(hostel, month_start))


class PaymentViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, OpsViewSet
):
    queryset = Payment.objects.select_related(
        "charge__tenancy__resident",
        "charge__tenancy__flat__building",
        "charge__tenancy__room__unit__building",
        "charge__tenancy__seat__room__unit__building",
    )
    serializer_class = PaymentSerializer
    filter_params = {"status": "status", "charge": "charge_id"}

    def filter_queryset(self, queryset):
        return self._narrow(super().filter_queryset(queryset))

    def _narrow(self, queryset):
        """The list filters other than status, shared by the list and its summary."""
        params = self.request.query_params
        if q := params.get("q", "").strip():
            queryset = queryset.filter(
                people_filter("charge__tenancy__resident__", q) | Q(transaction_id__icontains=q)
            )
        if method := params.get("method"):
            queryset = queryset.filter(method=method)
        own = Q(recorded_by=F("charge__tenancy__resident"))
        if params.get("source") == "customer":
            queryset = queryset.filter(own)
        elif params.get("source") == "office":
            queryset = queryset.filter(Q(recorded_by__isnull=True) | ~own)
        for name, lookup, suffix in (
            ("month", "charge__period", "-01"),
            ("from", "paid_at__date__gte", ""),
            ("to", "paid_at__date__lte", ""),
        ):
            if value := params.get(name):
                try:
                    queryset = queryset.filter(**{lookup: date.fromisoformat(value + suffix)})
                except ValueError:
                    return queryset.none()
        return queryset

    @action(detail=False)
    def summary(self, request):
        """Count and total per status, honouring every list filter except status."""
        queryset = self._narrow(self.get_queryset())
        data = {value: {"count": 0, "total": "0.00"} for value in Payment.Status.values}
        for row in queryset.order_by().values("status").annotate(n=Count("id"), total=Sum("amount")):
            data[row["status"]] = {"count": row["n"], "total": f"{row['total']:.2f}"}
        return Response(data)

    def perform_create(self, serializer):
        # Admin-recorded payments are confirmed straight away.
        serializer.save(recorded_by=self.request.user, status=Payment.Status.CONFIRMED)

    def _set(self, status_):
        payment = self.get_object()
        payment.status = status_
        payment.save(update_fields=["status"])
        return Response(self.get_serializer(payment).data)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return self._set(Payment.Status.CONFIRMED)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._set(Payment.Status.REJECTED)


class NoticeViewSet(ModelViewSet):
    permission_classes = [IsAdminRole]
    pagination_class = DefaultPagination
    queryset = Notice.objects.all()
    serializer_class = NoticeSerializer

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ServiceRequestViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    OpsViewSet,
):
    queryset = ServiceRequest.objects.select_related(
        "resident", "tenancy__flat", "tenancy__room", "tenancy__seat"
    )
    serializer_class = ServiceRequestSerializer
    filter_params = {"status": "status"}
    http_method_names = ["get", "patch", "head", "options"]
