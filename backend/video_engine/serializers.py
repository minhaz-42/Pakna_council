from rest_framework import serializers


class VideoStartSerializer(serializers.Serializer):
    prompt = serializers.CharField()
    backend = serializers.CharField(required=False, allow_blank=True)
    duration = serializers.FloatField(required=False)
    fps = serializers.IntegerField(required=False)
    resolution = serializers.ChoiceField(required=False, choices=["480p", "720p"]) 
    user_params = serializers.DictField(required=False, child=serializers.CharField(), allow_empty=True)

    def validate_duration(self, value):
        if value is None:
            return value
        if value < 5 or value > 15:
            raise serializers.ValidationError("Duration must be between 5 and 15 seconds.")
        return value

    def validate_fps(self, value):
        if value is None:
            return value
        if value < 12 or value > 24:
            raise serializers.ValidationError("FPS must be between 12 and 24.")
        return value
