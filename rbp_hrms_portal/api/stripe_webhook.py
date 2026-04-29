import frappe
from frappe import _
from frappe.utils import now_datetime

from rbp_hrms_portal.api.signup import provision_user_for_signup
from rbp_hrms_portal.provisioning.site_manager import (
    enqueue_provision_site,
    reactivate_client_site,
    suspend_client_site,
)


def _get_subscription_settings():
    settings = frappe.get_single("RBP HRMS Subscription Settings")
    if not settings.stripe_secret_key or not settings.stripe_webhook_secret:
        frappe.throw(_("Stripe webhook settings are incomplete."))
    return settings


def _fetch_signup_from_event(event_data):
    metadata = event_data.get("metadata") or {}
    signup_name = metadata.get("signup_id")
    if signup_name:
        try:
            return frappe.get_doc("RBP HRMS Signup", signup_name)
        except frappe.DoesNotExistError:
            pass

    customer_id = event_data.get("customer")
    if customer_id:
        signup = frappe.get_all(
            "RBP HRMS Signup",
            filters={"stripe_customer_id": customer_id},
            fields=["name"],
            limit_page_length=1,
        )
        if signup:
            return frappe.get_doc("RBP HRMS Signup", signup[0].name)

    email = metadata.get("email")
    if email:
        signup = frappe.get_all(
            "RBP HRMS Signup",
            filters={"email": email},
            fields=["name"],
            limit_page_length=1,
        )
        if signup:
            return frappe.get_doc("RBP HRMS Signup", signup[0].name)

    return None


def _disable_user(signup):
    if not signup.user:
        return

    try:
        user = frappe.get_doc("User", signup.user)
        user.enabled = 0
        user.save(ignore_permissions=True)
    except Exception as error:
        frappe.log_error(error, "RBP HRMS User Disable Error")


def _activate_user(signup):
    if not signup.user:
        return

    try:
        user = frappe.get_doc("User", signup.user)
        user.enabled = 1
        user.save(ignore_permissions=True)
    except Exception as error:
        frappe.log_error(error, "RBP HRMS User Activation Error")


def _update_status(signup, status, subscription_id=None, subscription_status=None):
    changes = {
        "status": status,
        "stripe_subscription_id": subscription_id or signup.stripe_subscription_id,
        "stripe_subscription_status": subscription_status or signup.stripe_subscription_status,
    }
    if status == "Active" and not signup.activated_on:
        changes["activated_on"] = now_datetime()
    if status == "Cancelled":
        changes["cancelled_on"] = now_datetime()

    signup.db_set(changes)


@frappe.whitelist(allow_guest=True)
def handle():
    import stripe

    payload = frappe.local.request.get_data(as_text=True)
    signature = frappe.local.request.headers.get("Stripe-Signature")
    settings = _get_subscription_settings()
    stripe.api_key = settings.stripe_secret_key

    try:
        event = stripe.Webhook.construct_event(payload, signature, settings.stripe_webhook_secret)
    except ValueError as error:
        frappe.log_error(error, "RBP HRMS Stripe Webhook Error")
        frappe.local.response.http_status_code = 400
        return {"error": "Invalid payload."}
    except stripe.error.SignatureVerificationError as error:
        frappe.log_error(error, "RBP HRMS Stripe Webhook Error")
        frappe.local.response.http_status_code = 400
        return {"error": "Invalid signature."}

    event_data = event.get("data", {}).get("object", {})
    signup = _fetch_signup_from_event(event_data)
    if not signup:
        frappe.logger("rbp_hrms_portal").warning(
            f"Stripe webhook received for unknown signup, event={event['type']}"
        )
        return {"status": "ignored"}

    if signup.last_webhook_event == event.id:
        return {"status": "duplicate"}

    event_type = event["type"]
    try:
        if event_type == "checkout.session.completed":
            signup.db_set(
                {
                    "stripe_checkout_session_id": event_data.get("id"),
                    "stripe_customer_id": event_data.get("customer"),
                    "stripe_subscription_id": event_data.get("subscription") or signup.stripe_subscription_id,
                    "status": "Checkout Created",
                }
            )
            if event_data.get("subscription"):
                signup.db_set(
                    {
                        "status": "Active",
                        "stripe_subscription_status": event_data.get("status") or "active",
                    }
                )
                provision_user_for_signup(signup)
                _activate_user(signup)
                enqueue_provision_site(signup.name)
        elif event_type in ("customer.subscription.created", "customer.subscription.updated"):
            subscription_status = event_data.get("status")
            status = "Active" if subscription_status in ("active", "trialing") else "Payment Failed"
            _update_status(
                signup,
                status,
                subscription_id=event_data.get("id"),
                subscription_status=subscription_status,
            )
            if status == "Active":
                provision_user_for_signup(signup)
                _activate_user(signup)
                if signup.provisioning_status != "Completed":
                    enqueue_provision_site(signup.name)
                else:
                    reactivate_client_site(signup.name)
            else:
                _disable_user(signup)
                if frappe.get_single("RBP HRMS Subscription Settings").failed_payment_grace_period_days == 0:
                    suspend_client_site(signup.name)
        elif event_type == "customer.subscription.deleted":
            _update_status(
                signup,
                "Cancelled",
                subscription_id=event_data.get("id"),
                subscription_status=event_data.get("status"),
            )
            _disable_user(signup)
            if frappe.get_single("RBP HRMS Subscription Settings").suspend_on_subscription_cancelled:
                suspend_client_site(signup.name)
        elif event_type == "invoice.payment_succeeded":
            subscription_id = event_data.get("subscription")
            _update_status(signup, "Active", subscription_id=subscription_id, subscription_status=event_data.get("status"))
            _activate_user(signup)
            if signup.provisioning_status != "Completed":
                enqueue_provision_site(signup.name)
            else:
                reactivate_client_site(signup.name)
        elif event_type == "invoice.payment_failed":
            subscription_id = event_data.get("subscription")
            _update_status(signup, "Payment Failed", subscription_id=subscription_id, subscription_status=event_data.get("status"))
            _disable_user(signup)
            if frappe.get_single("RBP HRMS Subscription Settings").failed_payment_grace_period_days == 0:
                suspend_client_site(signup.name)
        else:
            frappe.logger("rbp_hrms_portal").info(f"Stripe event ignored: {event_type}")
    except Exception as error:
        frappe.log_error(error, "RBP HRMS Stripe Webhook Processing Error")
        signup.db_set("status", "Provisioning Failed")

    signup.db_set("last_webhook_event", event.id)
    return {"status": "processed"}
