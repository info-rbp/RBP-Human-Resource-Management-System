from __future__ import annotations

import frappe
from frappe import _

from hrms.saas.tenant import is_billing_status_suspended, is_control_site, is_saas_tenant_site

ALLOWED_SUSPENDED_PATH_PREFIXES = (
	"/api/method/hrms.saas.billing.",
	"/api/method/login",
	"/api/method/logout",
	"/assets",
	"/files",
	"/hr",
	"/hrms",
	"/login",
	"/logout",
)


def _is_privileged_user(user: str | None) -> bool:
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True

	try:
		return "System Manager" in frappe.get_roles(user)
	except Exception:
		return False


def _is_allowed_path() -> bool:
	path = getattr(frappe.local.request, "path", "") if getattr(frappe.local, "request", None) else ""
	return any(path.startswith(prefix) for prefix in ALLOWED_SUSPENDED_PATH_PREFIXES)


def validate_login_access(login_manager=None) -> None:
	if is_control_site() or not is_saas_tenant_site() or not is_billing_status_suspended():
		return

	user = frappe.form_dict.get("usr")
	if _is_privileged_user(user):
		return

	frappe.throw(
		_("This tenant is suspended because billing requires attention. Please contact your administrator."),
		frappe.AuthenticationError,
	)


def enforce_request_access() -> None:
	if is_control_site() or not is_saas_tenant_site() or not is_billing_status_suspended():
		return

	if _is_allowed_path():
		return

	if _is_privileged_user(frappe.session.user):
		return

	frappe.throw(
		_("This tenant is suspended because billing requires attention. Please contact your administrator."),
		frappe.PermissionError,
	)
