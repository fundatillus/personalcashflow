from django.urls import path

from . import views

app_name = "plans"
urlpatterns = [
    path("", views.PlanList.as_view(), name="list"),
    path("plans/new/", views.PlanCreate.as_view(), name="create"),
    path("plans/<int:pk>/", views.PlanDetail.as_view(), name="detail"),
    path("plans/<int:pk>/edit/", views.PlanUpdate.as_view(), name="update"),
    path("plans/<int:pk>/delete/", views.PlanDelete.as_view(), name="delete"),
]
