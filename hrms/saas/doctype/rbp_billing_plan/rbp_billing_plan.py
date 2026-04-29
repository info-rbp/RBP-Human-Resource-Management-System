from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from hrms.saas.constants import DEFAULT_INCLUDED_EMPLOYEES


class RBPBillingPlan(Document):
	def validate(self):
		if not self.included_employees:
			self.included_employees = DEFAULT_INCLUDED_EMPLOYEES
		if self.included_employees < 0:
			frappe.throw(_("Included employees cannot be negative."))
		if not self.base_price_id:
			frappe.throw(_("Base Stripe price ID is required."))

