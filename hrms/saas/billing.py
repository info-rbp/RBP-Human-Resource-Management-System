from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import getdate, today

from hrms.saas.signup import _get_stripe
from hrms.saas.tenant import (
	is_billing_status_suspended,
	is_control_site,
	is_saas_tenant_site,
	set_tenant_status,
	site_exists,
	update_tenant_site_config,
)


def _require_logged_in_user() -> None:
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in to manage billing."), frappe.PermissionError)
	if frappe.session.user != "Administrator" and "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only System Managers can manage billing."), frappe.PermissionError)


def _can_manage_billing() -> bool:
	if frappe.session.user == "Guest":
		return False
	return frappe.session.user == "Administrator" or "System Manager" in frappe.get_roles()


@frappe.whitelist()
def create_portal_session(tenant: str | None = None, return_url: str | None = None) -> dict:
	_require_logged_in_user()

	customer_id = None
	if is_control_site() and tenant:
		tenant_doc = frappe.get_doc("RBP Tenant", tenant)
		customer_id = tenant_doc.stripe_customer_id
	else:
		customer_id = frappe.conf.get("rbp_stripe_customer_id")

	if not customer_id:
		frappe.throw(_("No Stripe customer is linked to this tenant."))

	stripe = _get_stripe()
	session = stripe.billing_portal.Session.create(
		customer=customer_id,
		return_url=return_url or frappe.utils.get_url("/hrms/app-settings"),
	)
	return {"portal_url": session["url"]}


@frappe.whitelist()
def get_tenant_status(tenant: str | None = None) -> dict:
	if is_control_site() and tenant:
		tenant_doc = frappe.get_doc("RBP Tenant", tenant)
		return {
			"tenant": tenant_doc.name,
			"site_name": tenant_doc.site_name,
			"status": tenant_doc.status,
			"grace_ends_on": tenant_doc.grace_ends_on,
			"portal_enabled": bool(tenant_doc.stripe_customer_id and _can_manage_billing()),
		}

	if is_saas_tenant_site():
		return {
			"tenant": frappe.conf.get("rbp_tenant_id"),
			"site_name": frappe.local.site,
			"status": frappe.conf.get("rbp_billing_status"),
			"grace_ends_on": frappe.conf.get("rbp_billing_grace_ends_on"),
			"portal_enabled": bool(frappe.conf.get("rbp_stripe_customer_id") and _can_manage_billing()),
			"suspended": is_billing_status_suspended(),
		}

	return {"tenant": None, "site_name": frappe.local.site, "status": "Unmanaged", "portal_enabled": False}


def get_local_active_employee_count() -> int:
	return frappe.db.count("Employee", {"status": "Active"})


def _count_active_employees_for_site(site_name: str) -> int:
	if not site_exists(site_name):
		return 0

	current_site = frappe.local.site
	sites_path = getattr(frappe.local, "sites_path", ".")
	try:
		frappe.destroy()
		frappe.init(site_name, sites_path=sites_path)
		frappe.connect()
		return get_local_active_employee_count()
	finally:
		frappe.destroy()
		frappe.init(current_site, sites_path=sites_path)
		frappe.connect()


def _sync_extra_employee_quantity(tenant_doc) -> None:
	if not tenant_doc.stripe_subscription_id:
		return

	extra_price_id = tenant_doc.extra_employee_price_id or frappe.conf.get("stripe_extra_employee_price_id")
	if not extra_price_id:
		return

	extra_count = max((tenant_doc.active_employee_count or 0) - (tenant_doc.included_employees or 0), 0)
	if extra_count == 0 and not tenant_doc.stripe_extra_employee_subscription_item_id:
		tenant_doc.extra_employee_count = 0
		tenant_doc.save(ignore_permissions=True)
		return

	if extra_count == tenant_doc.extra_employee_count and tenant_doc.stripe_extra_employee_subscription_item_id:
		return

	stripe = _get_stripe()
	if tenant_doc.stripe_extra_employee_subscription_item_id:
		stripe.SubscriptionItem.modify(
			tenant_doc.stripe_extra_employee_subscription_item_id,
			quantity=extra_count,
			proration_behavior="none",
		)
	else:
		item = stripe.SubscriptionItem.create(
			subscription=tenant_doc.stripe_subscription_id,
			price=extra_price_id,
			quantity=extra_count,
			proration_behavior="none",
		)
		tenant_doc.stripe_extra_employee_subscription_item_id = item["id"]

	tenant_doc.extra_employee_count = extra_count
	tenant_doc.save(ignore_permissions=True)


def reconcile_employee_counts() -> None:
	if not is_control_site():
		return

	tenant_names = frappe.get_all(
		"RBP Tenant",
		filters={"status": ["in", ["Active", "Grace"]]},
		pluck="name",
	)
	for tenant_name in tenant_names:
		tenant_doc = frappe.get_doc("RBP Tenant", tenant_name)
		tenant_doc.active_employee_count = _count_active_employees_for_site(tenant_doc.site_name)
		_sync_extra_employee_quantity(tenant_doc)
		tenant_doc.save(ignore_permissions=True)

	frappe.db.commit()


def suspend_expired_grace_periods() -> None:
	if not is_control_site():
		return

	for tenant_name in frappe.get_all("RBP Tenant", filters={"status": "Grace"}, pluck="name"):
		tenant_doc = frappe.get_doc("RBP Tenant", tenant_name)
		if tenant_doc.grace_ends_on and getdate(tenant_doc.grace_ends_on) < getdate(today()):
			set_tenant_status(
				tenant_doc,
				"Suspended",
				reason="Billing grace period expired.",
			)


def apply_billing_status_to_sites() -> None:
	if not is_control_site():
		return

	for tenant_name in frappe.get_all("RBP Tenant", pluck="name"):
		update_tenant_site_config(frappe.get_doc("RBP Tenant", tenant_name))
