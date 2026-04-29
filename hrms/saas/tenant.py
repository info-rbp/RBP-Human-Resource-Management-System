from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterable
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_bench_path, getdate, now_datetime, today

from hrms.saas.constants import (
	DEFAULT_BILLING_GRACE_DAYS,
	DEFAULT_INCLUDED_EMPLOYEES,
	RESERVED_TENANT_SLUGS,
)

SLUG_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def get_control_site() -> str:
	return (frappe.conf.get("control_site") or frappe.conf.get("CONTROL_SITE") or "").strip()


def is_control_site() -> bool:
	control_site = get_control_site()
	return bool(control_site and frappe.local.site == control_site)


def get_base_domain() -> str:
	return (frappe.conf.get("base_domain") or frappe.conf.get("BASE_DOMAIN") or "").strip().strip(".")


def get_billing_grace_days() -> int:
	return cint(frappe.conf.get("billing_grace_days") or DEFAULT_BILLING_GRACE_DAYS)


def normalize_slug(slug: str | None) -> str:
	return (slug or "").strip().lower()


def build_site_name(slug: str, base_domain: str | None = None) -> str:
	base_domain = (base_domain or get_base_domain()).strip().strip(".")
	if not base_domain:
		frappe.throw(_("base_domain must be configured before creating tenants."))

	return f"{normalize_slug(slug)}.{base_domain}"


def validate_slug_value(slug: str, throw: bool = True) -> tuple[bool, str]:
	slug = normalize_slug(slug)
	error = ""

	if not slug:
		error = _("Tenant slug is required.")
	elif not SLUG_PATTERN.match(slug):
		error = _(
			"Tenant slug can contain lowercase letters, numbers, and hyphens, and must start and end with a letter or number."
		)
	elif slug in RESERVED_TENANT_SLUGS:
		error = _("This tenant slug is reserved.")

	if error and throw:
		frappe.throw(error)

	return (not error, error)


def site_exists(site_name: str) -> bool:
	sites_path = getattr(frappe.local, "sites_path", ".")
	return os.path.exists(os.path.join(sites_path, site_name, "site_config.json"))


def ensure_control_site() -> None:
	if not is_control_site():
		frappe.throw(_("This operation must be run from the configured control site."))


def get_default_billing_plan():
	plan_name = frappe.db.get_value("RBP Billing Plan", {"enabled": 1, "is_default": 1}, "name")
	if plan_name:
		return frappe.get_doc("RBP Billing Plan", plan_name)

	base_price_id = frappe.conf.get("stripe_base_price_id")
	if not base_price_id:
		frappe.throw(_("No default RBP Billing Plan exists and stripe_base_price_id is not configured."))

	plan = frappe.get_doc(
		{
			"doctype": "RBP Billing Plan",
			"plan_name": "Launch",
			"enabled": 1,
			"is_default": 1,
			"base_price_id": base_price_id,
			"extra_employee_price_id": frappe.conf.get("stripe_extra_employee_price_id") or "",
			"included_employees": DEFAULT_INCLUDED_EMPLOYEES,
		}
	)
	plan.insert(ignore_permissions=True)
	return plan


def get_tenant_for_current_site():
	if frappe.conf.get("rbp_tenant_id") and frappe.db.exists("RBP Tenant", frappe.conf.rbp_tenant_id):
		return frappe.get_doc("RBP Tenant", frappe.conf.rbp_tenant_id)

	site_name = frappe.local.site
	tenant_name = frappe.db.get_value("RBP Tenant", {"site_name": site_name}, "name")
	return frappe.get_doc("RBP Tenant", tenant_name) if tenant_name else None


def find_tenant(**filters):
	tenant_name = frappe.db.get_value("RBP Tenant", filters, "name")
	return frappe.get_doc("RBP Tenant", tenant_name) if tenant_name else None


def find_tenant_from_stripe_object(stripe_object: dict):
	metadata = stripe_object.get("metadata") or {}
	tenant_name = metadata.get("tenant") or metadata.get("tenant_name")
	if tenant_name and frappe.db.exists("RBP Tenant", tenant_name):
		return frappe.get_doc("RBP Tenant", tenant_name)

	client_reference_id = stripe_object.get("client_reference_id")
	if client_reference_id and frappe.db.exists("RBP Tenant", client_reference_id):
		return frappe.get_doc("RBP Tenant", client_reference_id)

	for fieldname in ("subscription", "customer", "id"):
		value = stripe_object.get(fieldname)
		if not value:
			continue

		field = {
			"subscription": "stripe_subscription_id",
			"customer": "stripe_customer_id",
			"id": "stripe_checkout_session_id",
		}[fieldname]
		tenant = find_tenant(**{field: value})
		if tenant:
			return tenant

	return None


def get_grace_end_date() -> date:
	return getdate(add_days(today(), get_billing_grace_days()))


def set_tenant_status(
	tenant,
	status: str,
	*,
	grace_ends_on: str | date | None = None,
	reason: str | None = None,
	current_period_end: str | date | None = None,
) -> None:
	tenant.status = status
	if grace_ends_on is not None:
		tenant.grace_ends_on = grace_ends_on
	elif status != "Grace":
		tenant.grace_ends_on = None

	if current_period_end is not None:
		tenant.current_period_end = current_period_end

	if reason is not None:
		tenant.suspend_reason = reason

	tenant.save(ignore_permissions=True)
	frappe.db.commit()
	update_tenant_site_config(tenant)


def run_bench_command(args: Iterable[str], *, timeout: int = 900) -> subprocess.CompletedProcess[str]:
	command = ["bench", *args]
	return subprocess.run(
		command,
		cwd=get_bench_path(),
		check=True,
		capture_output=True,
		text=True,
		timeout=timeout,
	)


def bench_set_site_config(site_name: str, key: str, value) -> None:
	if isinstance(value, bool):
		value = "1" if value else "0"
	run_bench_command(["--site", site_name, "set-config", key, str(value)])


def update_tenant_site_config(tenant) -> None:
	if not tenant.site_name or not site_exists(tenant.site_name):
		return

	config = {
		"control_site": get_control_site(),
		"rbp_tenant_id": tenant.name,
		"rbp_tenant_slug": tenant.tenant_slug,
		"rbp_billing_status": tenant.status,
		"rbp_billing_grace_ends_on": str(tenant.grace_ends_on or ""),
		"rbp_billing_portal_enabled": bool(tenant.stripe_customer_id),
		"rbp_stripe_customer_id": tenant.stripe_customer_id or "",
	}
	for key, value in config.items():
		bench_set_site_config(tenant.site_name, key, value)


def set_branded_defaults() -> None:
	frappe.db.set_single_value("Navbar Settings", "app_logo", "/assets/hrms/images/rbp-hrms-logo.svg")
	frappe.db.set_default("desktop:home_page", "/desk/people")


def site_billing_status() -> str:
	return (frappe.conf.get("rbp_billing_status") or "").strip()


def is_saas_tenant_site() -> bool:
	return bool(frappe.conf.get("rbp_tenant_id") or site_billing_status())


def is_billing_status_suspended(status: str | None = None, grace_ends_on: str | None = None) -> bool:
	status = status or site_billing_status()
	if status in {"Suspended", "Canceled", "Provisioning Failed"}:
		return True

	if status == "Grace":
		grace_ends_on = grace_ends_on or frappe.conf.get("rbp_billing_grace_ends_on")
		return bool(grace_ends_on and getdate(grace_ends_on) < getdate(today()))

	return False


def update_subscription_item_ids(tenant, subscription: dict) -> None:
	items = ((subscription.get("items") or {}).get("data") or []) if subscription else []
	extra_price_id = tenant.extra_employee_price_id or frappe.conf.get("stripe_extra_employee_price_id")
	base_price_id = tenant.base_price_id or frappe.conf.get("stripe_base_price_id")

	for item in items:
		price_id = ((item.get("price") or {}).get("id") or "").strip()
		if base_price_id and price_id == base_price_id:
			tenant.stripe_base_subscription_item_id = item.get("id")
		elif extra_price_id and price_id == extra_price_id:
			tenant.stripe_extra_employee_subscription_item_id = item.get("id")


def mark_provisioning_failed(tenant, error: str) -> None:
	tenant.status = "Provisioning Failed"
	tenant.provisioning_state = "Failed"
	tenant.provisioning_error = error[-10000:]
	tenant.save(ignore_permissions=True)
	frappe.db.commit()
	update_tenant_site_config(tenant)


def mark_provisioned(tenant) -> None:
	tenant.status = "Active"
	tenant.provisioning_state = "Provisioned"
	tenant.provisioned_on = now_datetime()
	tenant.provisioning_error = ""
	tenant.save(ignore_permissions=True)
	frappe.db.commit()
	update_tenant_site_config(tenant)
