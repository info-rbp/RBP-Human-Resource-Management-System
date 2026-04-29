from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import frappe
from frappe import _
from frappe.utils import now_datetime

from hrms.saas.constants import (
	ACTIVE_STRIPE_STATUSES,
	GRACE_STRIPE_STATUSES,
	STRIPE_API_VERSION,
	SUSPENDED_STRIPE_STATUSES,
)
from hrms.saas.provisioning import enqueue_provisioning
from hrms.saas.tenant import (
	find_tenant,
	find_tenant_from_stripe_object,
	get_grace_end_date,
	set_tenant_status,
	update_subscription_item_ids,
	update_tenant_site_config,
)


def _get_stripe():
	try:
		import stripe
	except ImportError:
		frappe.throw(_("The stripe Python package is not installed. Run bench setup requirements."))

	api_key = frappe.conf.get("stripe_secret_key")
	if not api_key:
		frappe.throw(_("stripe_secret_key must be configured."))

	stripe.api_key = api_key
	stripe.api_version = STRIPE_API_VERSION
	return stripe


def _datetime_from_unix(timestamp: int | None):
	if not timestamp:
		return None
	return datetime.fromtimestamp(int(timestamp), timezone.utc).replace(tzinfo=None)


def _invoice_period_end(invoice: dict):
	lines = ((invoice.get("lines") or {}).get("data") or [])
	if not lines:
		return None
	period = lines[0].get("period") or {}
	return _datetime_from_unix(period.get("end"))


def _record_event(event: dict, payload: bytes):
	event_id = event.get("id")
	if not event_id:
		frappe.throw(_("Stripe event id is missing."))

	existing = frappe.db.exists("Stripe Webhook Event", event_id)
	if existing:
		return frappe.get_doc("Stripe Webhook Event", existing), True

	doc = frappe.get_doc(
		{
			"doctype": "Stripe Webhook Event",
			"stripe_event_id": event_id,
			"event_type": event.get("type"),
			"status": "Processing",
			"payload_hash": hashlib.sha256(payload).hexdigest(),
			"payload_json": json.dumps(event, indent=2, sort_keys=True),
		}
	)
	doc.insert(ignore_permissions=True)
	frappe.db.commit()
	return doc, False


def _save_event_success(event_doc, tenant=None) -> None:
	event_doc.status = "Processed"
	event_doc.processed_on = now_datetime()
	if tenant:
		event_doc.tenant = tenant.name
	event_doc.error = ""
	event_doc.save(ignore_permissions=True)
	frappe.db.commit()


def _save_event_error(event_doc, exc: Exception) -> None:
	event_doc.status = "Failed"
	event_doc.error = str(exc)[-10000:]
	event_doc.save(ignore_permissions=True)
	frappe.db.commit()


def _activate_tenant(tenant, *, current_period_end=None) -> None:
	if tenant.provisioning_state == "Provisioned":
		set_tenant_status(tenant, "Active", current_period_end=current_period_end)
	else:
		if current_period_end:
			tenant.current_period_end = current_period_end
		tenant.status = "Active"
		tenant.grace_ends_on = None
		tenant.save(ignore_permissions=True)
		frappe.db.commit()
		update_tenant_site_config(tenant)
		enqueue_provisioning(tenant)


def _handle_checkout_completed(session: dict):
	tenant = find_tenant_from_stripe_object(session)
	if not tenant:
		frappe.throw(_("No RBP Tenant matched this Checkout Session."))

	tenant.stripe_checkout_session_id = session.get("id")
	tenant.stripe_customer_id = session.get("customer") or tenant.stripe_customer_id
	tenant.stripe_subscription_id = session.get("subscription") or tenant.stripe_subscription_id
	tenant.save(ignore_permissions=True)

	if session.get("status") == "complete":
		_activate_tenant(tenant)
	else:
		update_tenant_site_config(tenant)

	return tenant


def _handle_invoice_paid(invoice: dict):
	tenant = find_tenant(stripe_subscription_id=invoice.get("subscription")) or find_tenant(
		stripe_customer_id=invoice.get("customer")
	)
	if not tenant:
		frappe.throw(_("No RBP Tenant matched this invoice."))

	tenant.stripe_customer_id = invoice.get("customer") or tenant.stripe_customer_id
	tenant.stripe_subscription_id = invoice.get("subscription") or tenant.stripe_subscription_id
	tenant.save(ignore_permissions=True)
	_activate_tenant(tenant, current_period_end=_invoice_period_end(invoice))
	return tenant


def _handle_invoice_payment_failed(invoice: dict):
	tenant = find_tenant(stripe_subscription_id=invoice.get("subscription")) or find_tenant(
		stripe_customer_id=invoice.get("customer")
	)
	if not tenant:
		frappe.throw(_("No RBP Tenant matched this invoice."))

	set_tenant_status(
		tenant,
		"Grace",
		grace_ends_on=get_grace_end_date(),
		reason="Stripe invoice payment failed.",
		current_period_end=_invoice_period_end(invoice),
	)
	return tenant


def _handle_subscription(subscription: dict):
	tenant = find_tenant_from_stripe_object(subscription) or find_tenant(
		stripe_subscription_id=subscription.get("id")
	)
	if not tenant:
		frappe.throw(_("No RBP Tenant matched this subscription."))

	tenant.stripe_customer_id = subscription.get("customer") or tenant.stripe_customer_id
	tenant.stripe_subscription_id = subscription.get("id") or tenant.stripe_subscription_id
	tenant.current_period_end = _datetime_from_unix(subscription.get("current_period_end"))
	update_subscription_item_ids(tenant, subscription)
	tenant.save(ignore_permissions=True)

	stripe_status = subscription.get("status")
	if stripe_status in ACTIVE_STRIPE_STATUSES:
		_activate_tenant(tenant, current_period_end=tenant.current_period_end)
	elif stripe_status in GRACE_STRIPE_STATUSES:
		set_tenant_status(
			tenant,
			"Grace",
			grace_ends_on=get_grace_end_date(),
			reason=f"Stripe subscription status is {stripe_status}.",
			current_period_end=tenant.current_period_end,
		)
	elif stripe_status == "canceled":
		set_tenant_status(tenant, "Canceled", reason="Stripe subscription was canceled.")
	elif stripe_status in SUSPENDED_STRIPE_STATUSES:
		set_tenant_status(tenant, "Suspended", reason=f"Stripe subscription status is {stripe_status}.")
	else:
		update_tenant_site_config(tenant)

	return tenant


def handle_event(event: dict):
	event_type = event.get("type")
	data_object = ((event.get("data") or {}).get("object") or {})

	if event_type == "checkout.session.completed":
		return _handle_checkout_completed(data_object)
	if event_type == "invoice.paid":
		return _handle_invoice_paid(data_object)
	if event_type == "invoice.payment_failed":
		return _handle_invoice_payment_failed(data_object)
	if event_type in {"customer.subscription.created", "customer.subscription.updated"}:
		return _handle_subscription(data_object)
	if event_type == "customer.subscription.deleted":
		tenant = _handle_subscription(data_object)
		set_tenant_status(tenant, "Canceled", reason="Stripe subscription was deleted.")
		return tenant

	return None


@frappe.whitelist(allow_guest=True, methods=["POST"])
def webhook():
	payload = frappe.request.get_data() if frappe.request else b""
	signature = frappe.get_request_header("Stripe-Signature")
	webhook_secret = frappe.conf.get("stripe_webhook_secret")

	try:
		if webhook_secret:
			stripe = _get_stripe()
			event = stripe.Webhook.construct_event(payload, signature, webhook_secret)
			if hasattr(event, "to_dict_recursive"):
				event = event.to_dict_recursive()
		elif frappe.conf.developer_mode:
			event = json.loads(payload.decode("utf-8"))
		else:
			frappe.throw(_("stripe_webhook_secret must be configured."))
	except Exception as exc:
		frappe.local.response.http_status_code = 400
		return {"ok": False, "error": str(exc)}

	event_doc, duplicate = _record_event(event, payload)
	if duplicate and event_doc.status == "Processed":
		return {"ok": True, "duplicate": True}

	try:
		tenant = handle_event(event)
		_save_event_success(event_doc, tenant)
		return {"ok": True}
	except Exception as exc:
		_save_event_error(event_doc, exc)
		raise
