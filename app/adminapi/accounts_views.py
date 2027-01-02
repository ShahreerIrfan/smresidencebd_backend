"""Accounts and finance: rent received, other income, expenses and the net of them."""

from datetime import date
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from app.rentals import services
from app.rentals.models import LedgerEntry, Payment, Tenancy

from .finance import ZERO, money, month_finance
from .permissions import IsAdminRole


class LedgerEntrySerializer(serializers.ModelSerializer):
    building_name = serializers.CharField(source="building.name", read_only=True, default=None)

    class Meta:
        model = LedgerEntry
        fields = [
            "id", "kind", "category", "amount", "date", "method", "building",
            "building_name", "note",
        ]

    def validate(self, attrs):
        kind = attrs.get("kind", getattr(self.instance, "kind", None))
        category = attrs.get("category", getattr(self.instance, "category", None))
        if category not in LedgerEntry.CATEGORIES[kind]:
            raise serializers.ValidationError({"category": "এই ধরনের জন্য খাতটি সঠিক নয়।"})
        return attrs


class LedgerEntryViewSet(ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = LedgerEntrySerializer
    queryset = LedgerEntry.objects.select_related("building")
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_create(self, serializer):
        serializer.save(recorded_by=self.request.user)


def add_months(month: date, n: int) -> date:
    index = month.year * 12 + month.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def monthly_totals(queryset, field, start, end):
    """{first day of month: total} for rows with start <= field < end."""
    rows = (
        queryset.filter(**{f"{field}__gte": start, f"{field}__lt": end})
        .annotate(m=TruncMonth(field))
        .values("m")
        .annotate(total=Sum("amount"))
        .order_by()
    )
    # TruncMonth of a datetime gives a datetime, of a date gives a date
    return {getattr(r["m"], "date", lambda: r["m"])(): r["total"] for r in rows}


def grouped(rows, key):
    totals = {}
    for row in rows:
        totals[row[key]] = totals.get(row[key], ZERO) + row["amount"]
    return [
        {"key": k, "amount": money(v)}
        for k, v in sorted(totals.items(), key=lambda item: item[1], reverse=True)
    ]


class FinanceView(APIView):
    """One month of accounts. Rent counts in the month the money was received."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        raw = request.query_params.get("month")
        try:
            month = date.fromisoformat(f"{raw}-01") if raw else services.month_start(timezone.localdate())
        except ValueError:
            raise serializers.ValidationError({"month": "Use YYYY-MM."})
        end = add_months(month, 1)
        received = Payment.objects.filter(status=Payment.Status.CONFIRMED)

        rent = [
            {
                "id": f"p{p.pk}",
                "date": timezone.localtime(p.paid_at).date(),
                "kind": "INCOME",
                "category": "RENT",
                "amount": p.amount,
                "method": p.method,
                "party": p.charge.tenancy.resident.full_name or p.charge.tenancy.resident.email,
                "note": p.note,
            }
            for p in received.filter(
                paid_at__date__gte=month, paid_at__date__lt=end
            ).select_related("charge__tenancy__resident")
        ]
        entries = LedgerEntry.objects.filter(date__gte=month, date__lt=end).select_related("building")
        other = [
            {
                "id": f"e{e.pk}",
                "date": e.date,
                "kind": e.kind,
                "category": e.category,
                "amount": e.amount,
                "method": e.method,
                "party": e.building.name if e.building else "",
                "note": e.note,
            }
            for e in entries
        ]
        ledger = sorted(rent + other, key=lambda r: r["date"], reverse=True)
        income = [r for r in ledger if r["kind"] == "INCOME"]
        expense = [r for r in ledger if r["kind"] == "EXPENSE"]
        total_in = sum((r["amount"] for r in income), ZERO)
        total_out = sum((r["amount"] for r in expense), ZERO)
        rent_total = sum((r["amount"] for r in rent), ZERO)

        first = add_months(month, -5)
        rents = monthly_totals(received, "paid_at", first, end)
        extra_in = monthly_totals(LedgerEntry.objects.filter(kind="INCOME"), "date", first, end)
        spent = monthly_totals(LedgerEntry.objects.filter(kind="EXPENSE"), "date", first, end)
        trend = []
        for n in range(6):
            m = add_months(first, n)
            trend.append({
                "month": m,
                "income": money(rents.get(m, ZERO) + extra_in.get(m, ZERO)),
                "expense": money(spent.get(m, ZERO)),
            })

        deposits = Tenancy.objects.filter(status=Tenancy.Status.ACTIVE).aggregate(
            t=Sum("security_deposit")
        )["t"] or Decimal("0")

        return Response({
            "month": month,
            "income": money(total_in),
            "rent_income": money(rent_total),
            "other_income": money(total_in - rent_total),
            "expense": money(total_out),
            "net": money(total_in - total_out),
            "outstanding": month_finance()["total_due"],
            "deposits": money(deposits),
            "income_by_category": grouped(income, "category"),
            "expense_by_category": grouped(expense, "category"),
            "income_by_method": grouped(income, "method"),
            "trend": trend,
            "ledger": [{**r, "amount": money(r["amount"])} for r in ledger],
        })
