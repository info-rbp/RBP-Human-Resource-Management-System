import frappe
from frappe import _
from frappe.utils import cint, get_url, now_datetime, validate_email_address


def _get_subscription_settings():
    settings = frappe.get_single("RBP HRMS Subscription Settings")
    if not settings.stripe_secret_key:
        frappe.throw(_("Stripe secret key has not been configured."))
    if not settings.stripe_price_id:
        frappe.throw(_("Stripe price ID has not been configured."))
    return settings


def _validate_signup_request(data):
    if not data.company_name:
        frappe.throw(_("Company name is required."))
    if not data.full_name:
        frappe.throw(_("Full name is required."))
    if not data.email:
        frappe.throw(_("Email address is required."))
    if not data.password:
        frappe.throw(_("Password is required."))
    if not data.confirm_password:
        frappe.throw(_("Please confirm your password."))
    if data.password != data.confirm_password:
        frappe.throw(_("Password and confirm password must match."))
    if not data.accept_terms:
        frappe.throw(_("You must accept the terms and conditions."))
    try:
        validate_email_address(data.email)
    except Exception:
        frappe.throw(_("Enter a valid email address."))
    if len(data.password) < 8:
        frappe.throw(_("Password must be at least 8 characters."))


def _prevent_duplicate_signup(email):
    if frappe.db.exists("RBP HRMS Signup", {"email": email}):
        frappe.throw(_("A signup already exists for this email address."))
    if frappe.db.exists("User", email):
        frappe.throw(_("A user already exists with this email address."))


def _get_or_create_stripe_customer(data, settings, signup):
    import stripe

    stripe.api_key = settings.stripe_secret_key
    customers = stripe.Customer.list(email=data.email, limit=1).data
    if customers:
        return customers[0]

    return stripe.Customer.create(
        email=data.email,
        name=data.full_name,
        phone=data.phone,
        metadata={
            "signup_id": signup.name,
            "company_name": data.company_name,
            "email": data.email,
        },
    )


def _create_disabled_user_for_signup(signup, data, settings):
    if not settings.enable_auto_user_creation:
        return None

    if not settings.default_role:
        frappe.throw(_("Default role is required for auto user creation."))

    if frappe.db.exists("User", data.email):
        return frappe.get_doc("User", data.email)

    user = frappe.get_doc(
        {
            "doctype": "User",
            "email": data.email,
            "first_name": data.full_name or data.email.split("@")[0],
            "enabled": 0,
            "user_type": "System User",
            "new_password": data.password,
            "send_welcome_email": 0,
        }
    )
    user.insert(ignore_permissions=True)
    user.add_roles(settings.default_role)
    return user


@frappe.whitelist(allow_guest=True)
def create_checkout_session(
    company_name=None,
    full_name=None,
    email=None,
    phone=None,
    password=None,
    confirm_password=None,
    accept_terms=None,
):
    data = frappe._dict(
        {
            "company_name": (company_name or "").strip(),
            "full_name": (full_name or "").strip(),
            "email": (email or "").strip().lower(),
            "phone": (phone or "").strip(),
            "password": password or "",
            "confirm_password": confirm_password or "",
            "accept_terms": cint(accept_terms),
        }
    )

    _validate_signup_request(data)
    _prevent_duplicate_signup(data.email)
    settings = _get_subscription_settings()

    signup = frappe.new_doc("RBP HRMS Signup")
    signup.company_name = data.company_name
    signup.full_name = data.full_name
    signup.email = data.email
    signup.phone = data.phone
    signup.status = "Draft"
    signup.site_name = ""
    signup.created_on = now_datetime()
    signup.save(ignore_permissions=True)

    customer = _get_or_create_stripe_customer(data, settings, signup)

    import stripe

    stripe.api_key = settings.stripe_secret_key
    session = stripe.checkout.Session.create(
        customer=customer.id,
        mode="subscription",
        line_items=[{"price": settings.stripe_price_id, "quantity": 1}],
        subscription_data={
            "metadata": {
                "signup_id": signup.name,
                "company_name": data.company_name,
                "email": data.email,
            }
        },
        payment_method_types=["card"],
        success_url=settings.success_url or f"{get_url()}/signup-success",
        cancel_url=settings.cancel_url or f"{get_url()}/signup-cancelled",
        metadata={
            "signup_id": signup.name,
            "company_name": data.company_name,
            "email": data.email,
        },
    )

    signup.stripe_customer_id = customer.id
    signup.stripe_checkout_session_id = session.id
    signup.status = "Checkout Created"

    user_doc = _create_disabled_user_for_signup(signup, data, settings)
    if user_doc:
        signup.user = user_doc.name

    signup.save(ignore_permissions=True)

    return {"checkout_url": session.url}


def provision_user_for_signup(signup):
    settings = _get_subscription_settings()
    if not settings.enable_auto_user_creation:
        return

    if not signup.user and frappe.db.exists("User", signup.email):
        signup.user = frappe.get_doc("User", signup.email).name

    if not signup.user:
        signup.status = "Provisioning Failed"
        signup.save(ignore_permissions=True)
        frappe.log_error(
            message=_("Auto user provisioning failed because no user record exists."),
            title="RBP HRMS Signup Provisioning",
        )
        return

    user = frappe.get_doc("User", signup.user)
    user.enabled = 1
    user.save(ignore_permissions=True)
    if settings.default_role:
        user.add_roles(settings.default_role)
    signup.db_set("user", user.name)
