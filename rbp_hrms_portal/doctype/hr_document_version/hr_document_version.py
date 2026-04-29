import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class HRDocumentVersion(Document):
    def validate(self):
        if not self.version_number:
            self.version_number = self.get_next_version_number()
        if not self.uploaded_by:
            self.uploaded_by = frappe.session.user
        if not self.uploaded_on:
            self.uploaded_on = now_datetime()
        self.validate_file_attachment()

    def on_update(self):
        if self.is_current_version:
            self.mark_as_current_version()

    def get_next_version_number(self):
        last_version = frappe.get_all(
            "HR Document Version",
            filters={"hr_document": self.hr_document},
            fields=["version_number"],
            order_by="version_number desc",
            limit_page_length=1,
        )
        return (last_version[0].version_number + 1) if last_version else 1

    def validate_file_attachment(self):
        if not self.file:
            frappe.throw(_("A file attachment is required for document versions."))

    def mark_as_current_version(self):
        document = frappe.get_doc("HR Document", self.hr_document)
        document.current_version = self.name
        document.save(ignore_permissions=True)

    def has_permission(self, perm):
        if frappe.has_role("System Manager"):
            return True

        document = frappe.get_doc("HR Document", self.hr_document)
        return document.has_permission(perm)
