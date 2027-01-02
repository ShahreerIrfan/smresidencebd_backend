from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone

from . import services
from .models import (
    LedgerEntry,
    Notice,
    NoticeRead,
    Payment,
    RentalApplication,
    RentCharge,
    ServiceRequest,
    Tenancy,
)


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    fields = ("amount", "method", "transaction_id", "paid_at", "status", "note")
    readonly_fields = ()


class RentChargeInline(admin.TabularInline):
    model = RentCharge
    extra = 0
    fields = ("period", "amount", "due_date", "note")
    show_change_link = True


@admin.register(Tenancy)
class TenancyAdmin(admin.ModelAdmin):
    list_display = (
        "resident",
        "place",
        "monthly_rent",
        "due_day",
        "start_date",
        "end_date",
        "status",
    )
    list_filter = ("status",)
    search_fields = ("resident__email", "resident__full_name")
    raw_id_fields = ("resident", "flat", "room", "seat")
    date_hierarchy = "start_date"
    inlines = [RentChargeInline]

    @admin.display(description="Rented")
    def place(self, obj):
        return obj.target

    def get_changeform_initial_data(self, request):
        return {"status": Tenancy.Status.ACTIVE}


@admin.register(RentCharge)
class RentChargeAdmin(admin.ModelAdmin):
    list_display = ("tenancy", "period", "amount", "paid", "due_date", "state")
    list_filter = ("period",)
    search_fields = ("tenancy__resident__email", "tenancy__resident__full_name")
    raw_id_fields = ("tenancy",)
    date_hierarchy = "period"
    inlines = [PaymentInline]

    @admin.display(description="Paid")
    def paid(self, obj):
        return obj.paid_amount

    @admin.display(description="Status")
    def state(self, obj):
        return obj.get_status_display()

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for obj in instances:
            if isinstance(obj, Payment) and not obj.recorded_by_id:
                obj.recorded_by = request.user
            obj.save()
        for obj in formset.deleted_objects:
            obj.delete()
        formset.save_m2m()


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "charge",
        "amount",
        "method",
        "transaction_id",
        "paid_at",
        "status",
        "recorded_by",
    )
    list_filter = ("status", "method")
    search_fields = ("transaction_id", "charge__tenancy__resident__email")
    raw_id_fields = ("charge",)
    readonly_fields = ("recorded_by",)
    actions = ["confirm_payments", "reject_payments"]

    def save_model(self, request, obj, form, change):
        if not obj.recorded_by_id:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Confirm selected payments")
    def confirm_payments(self, request, queryset):
        n = queryset.update(status=Payment.Status.CONFIRMED)
        self.message_user(request, f"{n} payment(s) confirmed.")

    @admin.action(description="Reject selected payments")
    def reject_payments(self, request, queryset):
        n = queryset.update(status=Payment.Status.REJECTED)
        self.message_user(request, f"{n} payment(s) rejected.")


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ("title", "resident", "kind", "category", "status", "created_at")
    list_filter = ("kind", "category", "status")
    search_fields = ("title", "resident__email", "resident__full_name")
    raw_id_fields = ("resident", "tenancy")
    list_editable = ("status",)


@admin.register(Notice)
class NoticeAdmin(admin.ModelAdmin):
    list_display = ("title", "audience", "building", "flat", "room", "is_published", "published_at")
    list_filter = ("audience", "is_published")
    search_fields = ("title", "body")
    raw_id_fields = ("flat", "room")
    readonly_fields = ("created_by", "published_at")

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(NoticeRead)
class NoticeReadAdmin(admin.ModelAdmin):
    list_display = ("notice", "user", "read_at")
    raw_id_fields = ("notice", "user")


@admin.register(RentalApplication)
class RentalApplicationAdmin(admin.ModelAdmin):
    list_display = ("applicant", "room_type", "place", "status", "created_at")
    list_filter = ("status", "room_type")
    search_fields = ("applicant__email", "applicant__full_name")
    raw_id_fields = ("applicant", "flat", "room", "seat")
    readonly_fields = ("reviewed_by", "reviewed_at")
    actions = ["approve", "reject"]

    @admin.display(description="Asked for")
    def place(self, obj):
        return obj.target or "—"

    @admin.action(description="Approve (creates an active tenancy for the chosen place)")
    def approve(self, request, queryset):
        for app in queryset.filter(status=RentalApplication.Status.SUBMITTED):
            try:
                services.approve_application(app, request.user)
            except ValidationError as exc:
                self.message_user(
                    request, f"{app.applicant}: {'; '.join(exc.messages)}", messages.ERROR
                )
                continue
            self.message_user(request, f"{app.applicant}: approved.")

    @admin.action(description="Reject selected applications")
    def reject(self, request, queryset):
        n = queryset.filter(status=RentalApplication.Status.SUBMITTED).update(
            status=RentalApplication.Status.REJECTED,
            reviewed_by=request.user,
            reviewed_at=timezone.now(),
        )
        self.message_user(request, f"{n} application(s) rejected.")


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = ("date", "kind", "category", "amount", "building", "note")
    list_filter = ("kind", "category")
