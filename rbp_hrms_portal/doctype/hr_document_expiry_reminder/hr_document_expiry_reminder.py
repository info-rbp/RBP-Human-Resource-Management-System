import frappe
from frappe.model.document import Document


class HRDocumentExpiryReminder(Document):
    def has_permission(self, perm):
        if frappe.has_role("System Manager"):
            return True

        if frappe.has_role(["HR Manager", "HR User", "Payroll Manager", "Payroll User"]):
            return True

        employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "name")
        if employee and self.employee == employee:
            return perm == "read"

        return False
