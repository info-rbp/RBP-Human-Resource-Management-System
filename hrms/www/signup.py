import frappe

from hrms.saas.constants import FULL_BRAND_NAME, SHORT_BRAND_NAME

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.csrf_token = frappe.sessions.get_csrf_token()
	context.brand_name = FULL_BRAND_NAME
	context.short_brand_name = SHORT_BRAND_NAME
	context.base_domain = frappe.conf.get("base_domain") or ""
	context.terms_url = frappe.conf.get("rbp_terms_url") or ""
	context.privacy_url = frappe.conf.get("rbp_privacy_url") or ""
	context.support_url = frappe.conf.get("rbp_support_url") or "https://remotebusinesspartner.com"
	return context
