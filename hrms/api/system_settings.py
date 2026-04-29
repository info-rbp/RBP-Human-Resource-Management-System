import frappe
from frappe.utils import cint


@frappe.whitelist(allow_guest=True)
def get_user_pass_login_disabled():
	return cint(frappe.get_system_settings("disable_user_pass_login")) == 1
