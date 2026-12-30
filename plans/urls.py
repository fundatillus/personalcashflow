from django.urls import path

from . import views

app_name = "plans"
urlpatterns = [
    path("", views.PlanList.as_view(), name="list"),
    path("plans/new/", views.PlanCreate.as_view(), name="create"),
    path("plans/<int:pk>/", views.PlanDetail.as_view(), name="detail"),
    path("plans/<int:pk>/edit/", views.PlanUpdate.as_view(), name="update"),
    path("plans/<int:pk>/delete/", views.PlanDelete.as_view(), name="delete"),
    path("plans/<int:pk>/copy/", views.plan_copy, name="copy"),
    path("plans/<int:pk>/simulate/", views.plan_simulate, name="simulate"),
    path("plans/<int:pk>/compare/", views.PlanCompare.as_view(), name="compare"),
    path("plans/<int:pk>/apply/", views.plan_apply, name="apply"),
    path("plans/<int:plan_pk>/expenses/", views.ExpenseBulk.as_view(), name="expense_bulk"),
]
for kind, create, update, delete in [
    ("tax", views.TaxCreate, views.TaxUpdate, views.TaxDelete),
    ("income", views.IncomeCreate, views.IncomeUpdate, views.IncomeDelete),
    ("expense", views.ExpenseCreate, views.ExpenseUpdate, views.ExpenseDelete),
]:
    base = f"plans/<int:plan_pk>/{kind}/"
    urlpatterns += [
        path(f"{base}new/", create.as_view(), name=f"{kind}_create"),
        path(f"{base}<int:pk>/", update.as_view(), name=f"{kind}_update"),
        path(f"{base}<int:pk>/delete/", delete.as_view(), name=f"{kind}_delete"),
    ]
