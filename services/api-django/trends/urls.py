from django.urls import path

from trends.views import TrendsView

urlpatterns = [path("trends", TrendsView.as_view())]
