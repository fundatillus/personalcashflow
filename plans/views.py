from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from engine.formulas import FormulaError

from . import services
from .calculator import calculate
from .forms import BracketFormSet, ExpenseForm, IncomeForm, PlanForm, TaxForm
from .models import Expense, Income, Plan, Tax


def result_or_error(plan):
    try:
        return {"result": calculate(plan)}
    except FormulaError as error:
        return {"error": str(error)}


class OwnedPlanMixin:
    """Limit every lookup to the signed-in user; other people's plans return 404."""

    model = Plan

    def get_queryset(self):
        return super().get_queryset().for_user(self.request.user)


class PlanList(OwnedPlanMixin, ListView):
    def get_queryset(self):
        return super().get_queryset().filter(draft_of=None).prefetch_related("simulations")


class PlanDetail(OwnedPlanMixin, DetailView):
    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | result_or_error(self.object)


class PlanCreate(OwnedPlanMixin, CreateView):
    form_class = PlanForm

    def get_form_kwargs(self):
        # Set before validation so ownership never comes from submitted data.
        return super().get_form_kwargs() | {"instance": Plan(owner=self.request.user)}


class PlanUpdate(OwnedPlanMixin, UpdateView):
    form_class = PlanForm


class PlanDelete(OwnedPlanMixin, DeleteView):
    success_url = reverse_lazy("plans:list")


class PlanCompare(OwnedPlanMixin, DetailView):
    template_name = "plans/plan_compare.html"

    def get_queryset(self):
        return super().get_queryset().filter(draft_of__isnull=False).select_related("draft_of")

    def get_context_data(self, **kwargs):
        original = self.object.draft_of
        context = {
            "original": original,
            "outdated": original.updated_at != self.object.base_updated_at,
        }
        try:
            context["rows"] = services.compare(calculate(original), calculate(self.object))
        except FormulaError as error:
            context["error"] = str(error)
        return super().get_context_data(**kwargs) | context


def _owned_plan(request, pk):
    return get_object_or_404(Plan.objects.for_user(request.user), pk=pk)


@require_POST
def plan_copy(request, pk):
    copy = services.copy_to_next_year(_owned_plan(request, pk))
    messages.success(request, f"Copied to {copy.year}. Check its tax brackets and deductions.")
    return redirect(copy)


@require_POST
def plan_simulate(request, pk):
    try:
        simulation = services.start_simulation(_owned_plan(request, pk))
    except services.NotASimulation:
        raise Http404 from None
    return redirect(simulation)


@require_POST
def plan_apply(request, pk):
    try:
        plan = services.apply_simulation(_owned_plan(request, pk))
    except services.NotASimulation:
        raise Http404 from None
    messages.success(request, "Simulation applied.")
    return redirect(plan)


class PlanItemMixin:
    """Views for things inside a plan. The plan must belong to the signed-in user."""

    template_name = "plans/item_form.html"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.plan = _owned_plan(request, kwargs["plan_pk"])

    def get_queryset(self):
        return self.model.objects.filter(plan=self.plan)

    def get_success_url(self):
        return reverse("plans:detail", args=[self.plan.pk])

    def get_context_data(self, **kwargs):
        context = {"plan": self.plan, "kind": self.model._meta.verbose_name}
        if self.model is Expense:
            context |= result_or_error(self.plan)
        return super().get_context_data(**kwargs) | context

    def commit(self, form, change):
        """Make a change only if the whole plan can still be calculated afterwards."""
        try:
            with transaction.atomic():
                change()
                calculate(self.plan)
                self.plan.touch()
        except FormulaError as error:
            form.add_error(None, f"This change would break a formula. {error}")
            return self.render_to_response(self.get_context_data(form=form))
        return redirect(self.get_success_url())


class ItemEditMixin(PlanItemMixin):
    def form_valid(self, form):
        return self.commit(form, form.save)


class ItemCreate(ItemEditMixin, CreateView):
    def get_form_kwargs(self):
        return super().get_form_kwargs() | {"instance": self.model(plan=self.plan)}


class ItemUpdate(ItemEditMixin, UpdateView):
    pass


class ItemDelete(PlanItemMixin, DeleteView):
    template_name = "plans/item_confirm_delete.html"

    def form_valid(self, form):
        return self.commit(form, self.get_queryset().filter(pk=self.object.pk).delete)


class TaxEditMixin:
    """Adds the bracket rows, saved together with the tax."""

    def get_brackets(self, instance):
        data = self.request.POST if self.request.method == "POST" else None
        return BracketFormSet(data, instance=instance)

    def get_context_data(self, **kwargs):
        if "brackets" not in kwargs:
            kwargs["brackets"] = getattr(self, "brackets", None) or self.get_brackets(self.object)
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        self.brackets = self.get_brackets(form.instance)
        if not self.brackets.is_valid():
            return self.form_invalid(form)

        def change():
            form.save()
            self.brackets.save()

        return self.commit(form, change)


class TaxCreate(TaxEditMixin, ItemCreate):
    model, form_class = Tax, TaxForm


class TaxUpdate(TaxEditMixin, ItemUpdate):
    model, form_class = Tax, TaxForm


class TaxDelete(ItemDelete):
    model = Tax


class IncomeCreate(ItemCreate):
    model, form_class = Income, IncomeForm


class IncomeUpdate(ItemUpdate):
    model, form_class = Income, IncomeForm


class IncomeDelete(ItemDelete):
    model = Income


class ExpenseCreate(ItemCreate):
    model, form_class = Expense, ExpenseForm

    def get_initial(self):
        return {"category": self.request.GET.get("category", "")}


class ExpenseUpdate(ItemUpdate):
    model, form_class = Expense, ExpenseForm


class ExpenseDelete(ItemDelete):
    model = Expense
