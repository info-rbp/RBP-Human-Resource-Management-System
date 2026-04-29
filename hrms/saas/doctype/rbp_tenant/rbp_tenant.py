from __future__ import annotations

from frappe.model.document import Document

from hrms.saas.constants import DEFAULT_INCLUDED_EMPLOYEES
from hrms.saas.tenant import build_site_name, get_base_domain, normalize_slug, validate_slug_value


class RBPTenant(Document):
	def validate(self):
		self.tenant_slug = normalize_slug(self.tenant_slug)
		validate_slug_value(self.tenant_slug)

		if not self.base_domain:
			self.base_domain = get_base_domain()
		if not self.site_name and self.base_domain:
			self.site_name = build_site_name(self.tenant_slug, self.base_domain)
		if not self.status:
			self.status = "Pending"
		if not self.provisioning_state:
			self.provisioning_state = "Not Started"
		if not self.included_employees:
			self.included_employees = DEFAULT_INCLUDED_EMPLOYEES

		self.extra_employee_count = max(
			(self.active_employee_count or 0) - (self.included_employees or 0),
			0,
		)

