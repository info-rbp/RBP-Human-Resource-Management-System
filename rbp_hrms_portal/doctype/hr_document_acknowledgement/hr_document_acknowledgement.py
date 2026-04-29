import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import today


class HRDocumentAcknowledgement(Document):
    def validate(self):
        self.sync_status()

    def sync_status(self):
        if self.acknowledged_on and self.acknowledgement_status != "Acknowledged":
            self.acknowledgement_status = "Acknowledged"

        if self.acknowledgement_status == "Pending" and self.acknowledgement_due_date and self.acknowledgement_due_date < today():
            self.acknowledgement_status = "Overdue"

    def has_permission(self, perm):
        if frappe.has_role("System Manager"):
            return True

        if frappe.has_role(["HR Manager", "HR User"]):
            return True

        employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "name")
        if employee and self.employee == employee:
            return perm in ["read", "write"]

        return False
