import logging
from django.db import transaction
from django.utils import timezone

from .exceptions import ExpensePolicyViolation, InvalidStatusTransition
from .models import Expense
from .policies import can_approve, can_reject, can_reimburse, can_submit
from .tasks import notify_expense_decision

logger = logging.getLogger("apps.expenses")


@transaction.atomic
def submit_expense(*, actor, expense_id) -> Expense:
    expense = Expense.objects.select_for_update().get(pk=expense_id)

    if expense.user_id != actor.id:
        raise ExpensePolicyViolation("You can only submit your own expenses.")

    if not can_submit(actor, expense):
        raise InvalidStatusTransition(
            f"Only DRAFT expenses can be submitted. Current status: '{expense.status}'."
        )

    expense.status = Expense.Status.SUBMITTED
    expense.save(update_fields=["status", "updated_at"])
    logger.info("expense.submitted", extra={"expense_id": str(expense.id), "actor_id": str(actor.id)})
    return expense


@transaction.atomic
def approve_expense(*, actor, expense_id, request_id: str | None = None) -> Expense:
    expense = Expense.objects.select_for_update().select_related("category").get(pk=expense_id)

    if expense.status != Expense.Status.SUBMITTED:
        raise InvalidStatusTransition(
            f"Only SUBMITTED expenses can be approved. Current status: '{expense.status}'."
        )

    allowed, reason = can_approve(actor, expense)
    if not allowed:
        raise ExpensePolicyViolation(reason)

    expense.status = Expense.Status.APPROVED
    expense.approved_by = actor
    expense.approved_at = timezone.now()
    expense.rejection_reason = ""
    expense.save(
        update_fields=["status", "approved_by", "approved_at", "rejection_reason", "updated_at"]
    )

    logger.info("expense.approved", extra={"expense_id": str(expense.id), "actor_id": str(actor.id)})

    transaction.on_commit(
        lambda: notify_expense_decision.delay(
            str(expense.id),
            Expense.Status.APPROVED,
            request_id,
        )
    )
    return expense


@transaction.atomic
def reject_expense(*, actor, expense_id, rejection_reason: str, request_id: str | None = None) -> Expense:
    cleaned_reason = (rejection_reason or "").strip()
    if not cleaned_reason:
        raise InvalidStatusTransition("A rejection reason is required.")

    expense = Expense.objects.select_for_update().get(pk=expense_id)

    if expense.status != Expense.Status.SUBMITTED:
        raise InvalidStatusTransition(
            f"Only SUBMITTED expenses can be rejected. Current status: '{expense.status}'."
        )

    allowed, reason = can_reject(actor, expense)
    if not allowed:
        raise ExpensePolicyViolation(reason)

    expense.status = Expense.Status.REJECTED
    expense.approved_by = actor
    expense.approved_at = timezone.now()
    expense.rejection_reason = cleaned_reason
    expense.save(
        update_fields=["status", "approved_by", "approved_at", "rejection_reason", "updated_at"]
    )

    logger.info("expense.rejected", extra={"expense_id": str(expense.id), "actor_id": str(actor.id)})

    transaction.on_commit(
        lambda: notify_expense_decision.delay(
            str(expense.id),
            Expense.Status.REJECTED,
            request_id,
        )
    )
    return expense


@transaction.atomic
def reimburse_expense(*, actor, expense_id) -> Expense:
    expense = Expense.objects.select_for_update().get(pk=expense_id)

    if expense.status != Expense.Status.APPROVED:
        raise InvalidStatusTransition(
            f"Only APPROVED expenses can be reimbursed. Current status: '{expense.status}'."
        )

    allowed, reason = can_reimburse(actor, expense)
    if not allowed:
        raise ExpensePolicyViolation(reason)

    expense.status = Expense.Status.REIMBURSED
    expense.save(update_fields=["status", "updated_at"])
    logger.info("expense.reimbursed", extra={"expense_id": str(expense.id), "actor_id": str(actor.id)})
    return expense
