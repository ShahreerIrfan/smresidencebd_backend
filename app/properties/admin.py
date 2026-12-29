from django.contrib import admin

from .models import Building, Room, RoomImage, Unit


class UnitInline(admin.TabularInline):
    model = Unit
    extra = 0


class RoomImageInline(admin.TabularInline):
    model = RoomImage
    extra = 0


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("name", "area", "is_active")
    list_filter = ("is_active", "area")
    search_fields = ("name", "address")
    inlines = [UnitInline]


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("__str__", "building", "block", "floor", "unit_number")
    list_filter = ("building", "block")
    search_fields = ("unit_number", "building__name")


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "unit",
        "room_type",
        "capacity",
        "monthly_rent",
        "status",
    )
    list_filter = ("room_type", "status", "unit__building")
    search_fields = ("room_number", "unit__unit_number", "unit__building__name")
    inlines = [RoomImageInline]


@admin.register(RoomImage)
class RoomImageAdmin(admin.ModelAdmin):
    list_display = ("room", "caption", "is_cover", "created_at")
    list_filter = ("is_cover",)
