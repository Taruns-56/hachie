from django.urls import path

from dispatch import views

urlpatterns = [
    path("sos/", views.sos_queue, name="sos-queue"),

    path(
        "sos/<int:sos_id>/",
        views.sos_detail,
        name="sos-detail",
    ),

    path(
        "sos/<int:sos_id>/routes/",
        views.sos_route_recommendations,
        name="sos-route-recommendations",
    ),

    path(
        "sos/<int:sos_id>/assign/",
        views.create_assignment,
        name="create-assignment",
    ),

    path("units/", views.rescue_units_list, name="rescue-units"),

    path(
        "assignments/<int:assignment_id>/confirm/",
        views.confirm_assignment,
        name="confirm-assignment",
    ),
]