from decimal import Decimal
from .models import Expense
from .selectors import get_category_monthly_spend


def _role(user) -> str:
    return (getattr(user, "role", None) or "").lower()


def can_edit_or_delete(actor, expense: Expense) -> bool:
    return expense.user_id == actor.id and expense.status == Expense.Status.DRAFT


def can_submit(actor, expense: Expense) -> bool:
    return expense.user_id == actor.id and expense.status == Expense.Status.DRAFT


def can_approve(actor, expense: Expense) -> tuple[bool, str]:
    if expense.status != Expense.Status.SUBMITTED:
        return False, f"Only SUBMITTED expenses can be approved. Current status: '{expense.status}'."

    if expense.user_id == actor.id:
        return False, "You cannot approve your own expense."

    role = _role(actor)
    if role not in ["manager", "admin"] and not actor.is_superuser:
        return False, "Only managers or admins can approve expenses."

    if (
        role == "manager"
        and not actor.is_superuser
        and getattr(actor, "approval_limit", None) is not None
        and expense.amount > actor.approval_limit
    ):
        return (
            False,
            f"Expense amount ({expense.amount} {expense.currency}) exceeds your approval limit ({actor.approval_limit}).",
        )

    monthly_budget = expense.category.monthly_budget
    if monthly_budget and monthly_budget > Decimal("0.00"):
        already_spent = get_category_monthly_spend(
            expense.category, expense.expense_date.year, expense.expense_date.month
        )
        if already_spent + expense.amount > monthly_budget:
            return (
                False,
                f"Category monthly budget ({monthly_budget}) would be exceeded (current approved spend: {already_spent}).",
            )

    return True, ""


def can_reject(actor, expense: Expense) -> tuple[bool, str]:
    if expense.status != Expense.Status.SUBMITTED:
        return False, f"Only SUBMITTED expenses can be rejected. Current status: '{expense.status}'."

    if expense.user_id == actor.id:
        return False, "You cannot reject your own expense."

    role = _role(actor)
    if role not in ["manager", "admin"] and not actor.is_superuser:
        return False, "Only managers or admins can reject expenses."

    return True, ""


def can_reimburse(actor, expense: Expense) -> tuple[bool, str]:
    if expense.status != Expense.Status.APPROVED:
        return False, f"Only APPROVED expenses can be reimbursed. Current status: '{expense.status}'."

    role = _role(actor)
    if role not in ["finance", "admin"] and not actor.is_superuser:
        return False, "Only finance or admin users can reimburse approved expenses."

    return True, ""
