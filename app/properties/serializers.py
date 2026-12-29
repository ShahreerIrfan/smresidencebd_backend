from rest_framework import serializers

from .models import Room, RoomImage


class RoomImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoomImage
        fields = ["id", "image", "caption", "is_cover"]


class RoomSerializer(serializers.ModelSerializer):
    building = serializers.CharField(source="unit.building.name", read_only=True)
    area = serializers.CharField(source="unit.building.area", read_only=True)
    block = serializers.CharField(source="unit.block", read_only=True)
    floor = serializers.IntegerField(source="unit.floor", read_only=True)
    available_seats = serializers.IntegerField(read_only=True)
    cover_image = serializers.SerializerMethodField()

    class Meta:
        model = Room
        fields = [
            "id",
            "building",
            "area",
            "block",
            "floor",
            "room_number",
            "room_type",
            "capacity",
            "available_seats",
            "monthly_rent",
            "description",
            "cover_image",
        ]

    def get_cover_image(self, obj):
        images = list(obj.images.all())
        if not images:
            return None
        image = images[0]  # ordered: cover first
        request = self.context.get("request")
        url = image.image.url
        return request.build_absolute_uri(url) if request else url


class RoomDetailSerializer(RoomSerializer):
    images = RoomImageSerializer(many=True, read_only=True)

    class Meta(RoomSerializer.Meta):
        fields = RoomSerializer.Meta.fields + ["images"]
