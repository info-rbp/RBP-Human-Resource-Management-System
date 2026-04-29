FULL_BRAND_NAME = "Remote Business Partner Human Resource Management System"
SHORT_BRAND_NAME = "RBP HRMS"

DEFAULT_INCLUDED_EMPLOYEES = 25
DEFAULT_BILLING_GRACE_DAYS = 7
STRIPE_API_VERSION = "2026-02-25.clover"

CONTROL_PLANE_DOCTYPES = {
	"RBP Tenant",
	"RBP Billing Plan",
	"Stripe Webhook Event",
}

RESERVED_TENANT_SLUGS = {
	"admin",
	"administrator",
	"api",
	"app",
	"assets",
	"billing",
	"control",
	"desk",
	"files",
	"hr",
	"hrms",
	"login",
	"private",
	"signup",
	"static",
	"support",
	"www",
}

ACTIVE_STRIPE_STATUSES = {"active", "trialing"}
GRACE_STRIPE_STATUSES = {"past_due"}
SUSPENDED_STRIPE_STATUSES = {"canceled", "incomplete_expired", "paused", "unpaid"}
