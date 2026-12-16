from rest_framework import serializers


class PointSerializer(serializers.Serializer):
    week = serializers.DateField()
    skill = serializers.CharField()
    count = serializers.IntegerField()


class TrendsSerializer(serializers.Serializer):
    metric = serializers.ChoiceField(choices=["active", "new"])
    directions = serializers.ListField(child=serializers.CharField())
    points = PointSerializer(many=True)
