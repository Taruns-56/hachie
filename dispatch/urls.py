
from django.urls import path

from dispatch import views

urlpatterns = [
    path("sos/", views.sos_queue, name="sos-queue"),
    path("sos/<int:sos_id>/", views.sos_detail, name="sos-detail"),
]
