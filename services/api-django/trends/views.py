from typing import ClassVar

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from trends.serializers import TrendsSerializer
from trends.services import build_payload


class TrendsView(APIView):
    """GET /api/trends?metric=active|new&direction=...；只读，其他方法 DRF 自动回 405。"""

    http_method_names: ClassVar[list[str]] = ["get", "head", "options"]

    def get(self, request: Request) -> Response:
        data = build_payload(
            request.query_params.get("metric"), request.query_params.get("direction", "").strip()
        )
        return Response(TrendsSerializer(data).data)
