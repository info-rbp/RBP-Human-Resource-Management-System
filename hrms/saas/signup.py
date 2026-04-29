from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime, validate_email_address

from hrms.saas.constants import STRIPE_API_VERSION
from hrms.saas.tenant import (
	build_site_name,
	ensure_control_site,
	get_base_domain,
	get_default_billing_plan,
	site_exists,
	validate_slug_value,
)


def _get_stripe():
	try:
		import stripe
	except ImportError:
		frappe.throw(_("The stripe Python package is not installed. Run bench setup requirements."))

	api_key = frappe.conf.get("stripe_secret_key")
	if not api_key:
		frappe.throw(_("stripe_secret_key must be configured on the control site."))

	stripe.api_key = api_key
	stripe.api_version = STRIPE_API_VERSION
	return stripe


@frappe.whitelist(allow_guest=True, methods=["GET"])
def validate_slug(tenant_slug: str) -> dict:
	ensure_control_site()
	is_valid, error = validate_slug_value(tenant_slug, throw=False)
	site_name = ""

	if is_valid:
		site_name = build_site_name(tenant_slug)
		if frappe.db.exists("RBP Tenant", tenant_slug) or site_exists(site_name):
			is_valid = False
			error = _("This tenant is already taken.")

	return {"valid": is_valid, "error": error, "site_name": site_name}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def create_checkout_session(
	organization_name: str,
	admin_name: str,
	admin_email: str,
	tenant_slug: str,
) -> dict:
	ensure_control_site()
	validate_slug_value(tenant_slug)

	organization_name = (organization_name or "").strip()
	admin_name = (admin_name or "").strip()
	admin_email = validate_email_address(admin_email, throw=True)

	if not organization_name:
		frappe.throw(_("Organization name is required."))
	if not admin_name:
		frappe.throw(_("Admin name is required."))

	site_name = build_site_name(tenant_slug)
	if site_exists(site_name):
		frappe.throw(_("A Frappe site already exists for this tenant."))

	plan = get_default_billing_plan()
	existing_tenant = frappe.db.exists("RBP Tenant", tenant_slug)
	if existing_tenant:
		tenant = frappe.get_doc("RBP Tenant", existing_tenant)
		if tenant.status not in {"Pending", "Checkout Open", "Provisioning Failed", "Canceled"}:
			frappe.throw(_("This tenant is already being provisioned or is active."))
	else:
		tenant = frappe.get_doc(
			{
				"doctype": "RBP Tenant",
				"tenant_slug": tenant_slug,
				"organization_name": organization_name,
				"admin_name": admin_name,
				"admin_email": admin_email,
				"base_domain": get_base_domain(),
				"site_name": site_name,
				"status": "Pending",
				"provisioning_state": "Not Started",
				"plan": plan.name,
				"included_employees": plan.included_employees,
				"base_price_id": plan.base_price_id,
				"extra_employee_price_id": plan.extra_employee_price_id,
			}
		)
		tenant.insert(ignore_permissions=True)

	tenant.organization_name = organization_name
	tenant.admin_name = admin_name
	tenant.admin_email = admin_email
	tenant.base_domain = get_base_domain()
	tenant.site_name = site_name
	tenant.plan = plan.name
	tenant.included_employees = plan.included_employees
	tenant.base_price_id = plan.base_price_id
	tenant.extra_employee_price_id = plan.extra_employee_price_id
	tenant.status = "Checkout Open"
	tenant.checkout_started_on = now_datetime()

	stripe = _get_stripe()
	if tenant.stripe_customer_id:
		customer_id = tenant.stripe_customer_id
	else:
		customer = stripe.Customer.create(
			email=admin_email,
			name=organization_name,
			metadata={
				"tenant": tenant.name,
				"tenant_slug": tenant.tenant_slug,
				"site_name": tenant.site_name,
			},
		)
		customer_id = customer["id"]
		tenant.stripe_customer_id = customer_id

	success_url = frappe.utils.get_url(
		f"/signup?success=1&session_id={{CHECKOUT_SESSION_ID}}&tenant={tenant.tenant_slug}"
	)
	cancel_url = frappe.utils.get_url(f"/signup?tenant={tenant.tenant_slug}&checkout=cancelled")

	session = stripe.checkout.Session.create(
		mode="subscription",
		customer=customer_id,
		client_reference_id=tenant.name,
		line_items=[{"price": plan.base_price_id, "quantity": 1}],
		success_url=success_url,
		cancel_url=cancel_url,
		customer_update={"name": "auto"},
		metadata={
			"tenant": tenant.name,
			"tenant_slug": tenant.tenant_slug,
			"site_name": tenant.site_name,
		},
		subscription_data={
			"metadata": {
				"tenant": tenant.name,
				"tenant_slug": tenant.tenant_slug,
				"site_name": tenant.site_name,
			}
		},
	)

	tenant.stripe_checkout_session_id = session["id"]
	tenant.save(ignore_permissions=True)
	frappe.db.commit()

	return {
		"checkout_url": session["url"],
		"session_id": session["id"],
		"tenant": tenant.name,
		"site_name": tenant.site_name,
	}
