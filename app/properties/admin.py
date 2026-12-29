from django.contrib import admin

from .models import Amenity, Building, Photo, Room, Seat, Unit


class PhotoInline(admin.TabularInline):
    model = Photo
    extra = 0
    fk_name = None


class BuildingPhotoInline(PhotoInline):
    fk_name = "building"
    fields = ("image", "caption", "is_cover")


class UnitPhotoInline(PhotoInline):
    fk_name = "unit"
    fields = ("image", "caption", "is_cover")


class RoomPhotoInline(PhotoInline):
    fk_name = "room"
    fields = ("image", "caption", "is_cover")


class UnitInline(admin.TabularInline):
    model = Unit
    extra = 0
    fields = ("block", "floor", "unit_number", "whole_rent", "status")
    show_change_link = True


class RoomInline(admin.TabularInline):
    model = Room
    extra = 0
    fields = ("room_number", "whole_rent", "status")
    show_change_link = True


class SeatInline(admin.TabularInline):
    model = Seat
    extra = 0
    fields = ("seat_number", "rent", "status", "notes")


@admin.register(Amenity)
class AmenityAdmin(admin.ModelAdmin):
    list_display = ("name", "icon")
    search_fields = ("name",)


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("name", "area", "total_floors", "is_active")
    list_filter = ("is_active", "area")
    search_fields = ("name", "address", "landmark")
    filter_horizontal = ("amenities",)
    inlines = [UnitInline, BuildingPhotoInline]


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("__str__", "floor", "bedrooms", "whole_rent", "status")
    list_filter = ("building", "block", "status", "furnishing")
    search_fields = ("unit_number", "building__name")
    filter_horizontal = ("amenities",)
    inlines = [RoomInline, UnitPhotoInline]


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("__str__", "unit", "whole_rent", "status")
    list_filter = ("status", "unit__building")
    search_fields = ("room_number", "unit__unit_number", "unit__building__name")
    filter_horizontal = ("amenities",)
    inlines = [SeatInline, RoomPhotoInline]


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ("__str__", "rent", "status")
    list_filter = ("status", "room__unit__building")
    search_fields = ("seat_number", "room__room_number")


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ("__str__", "caption", "is_cover", "created_at")
    list_filter = ("is_cover",)
