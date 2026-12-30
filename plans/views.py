from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .models import Plan


class OwnedPlanMixin:
    """Limit every lookup to the signed-in user; other people's plans return 404."""

    model = Plan

    def get_queryset(self):
        return super().get_queryset().for_user(self.request.user)


class PlanFormMixin(OwnedPlanMixin):
    fields = ["name", "year", "needs_percent", "wants_percent", "savings_percent"]


class PlanList(OwnedPlanMixin, ListView):
    pass


class PlanDetail(OwnedPlanMixin, DetailView):
    pass


class PlanCreate(PlanFormMixin, CreateView):
    def get_form_kwargs(self):
        # Set before validation so ownership never comes from submitted data.
        return super().get_form_kwargs() | {"instance": Plan(owner=self.request.user)}


class PlanUpdate(PlanFormMixin, UpdateView):
    pass


class PlanDelete(OwnedPlanMixin, DeleteView):
    success_url = reverse_lazy("plans:list")
