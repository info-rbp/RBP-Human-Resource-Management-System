import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, get_url, human_size, now_datetime, today


class HRDocument(Document):
    def validate(self):
        self.set_uploaded_metadata()
        self.validate_file_upload()
        self.validate_linked_fields()
        self.apply_default_confidentiality()
        self.ensure_status_defaults()

    def on_update(self):
        self.sync_expiry_status()
        self.create_acknowledgement_records()

    def set_uploaded_metadata(self):
        if not self.uploaded_by:
            self.uploaded_by = frappe.session.user
        if not self.uploaded_on:
            self.uploaded_on = now_datetime()

        file_doc = self.get_file_doc()
        if file_doc:
            self.file_name = file_doc.file_name
            self.file_size = human_size(file_doc.file_size)
            if not file_doc.is_private:
                frappe.db.set_value("File", file_doc.name, "is_private", 1)

    def validate_file_upload(self):
        file_doc = self.get_file_doc()
        settings = frappe.get_single("HR Document Repository Settings")
        allowed = [ext.strip().lower() for ext in (settings.allowed_file_types or "pdf,doc,docx,jpg,png").split(",") if ext.strip()]
        if not file_doc:
            frappe.throw(_("A valid file attachment is required."))

        if file_doc.file_name:
            extension = file_doc.file_name.rsplit(".", 1)[-1].lower()
            if allowed and extension not in allowed:
                frappe.throw(_("File type {0} is not allowed. Allowed types: {1}").format(extension, ", ".join(allowed)))

        max_size = settings.max_file_size_mb or 10
        if file_doc.file_size and file_doc.file_size > max_size * 1024 * 1024:
            frappe.throw(_("File size for {0} exceeds the maximum {1} MB.").format(file_doc.file_name, max_size))

    def validate_linked_fields(self):
        if self.document_type == "Employee Document" and not self.linked_employee:
            frappe.throw(_("Employee documents must be linked to an Employee."))
        if self.document_type == "Payroll Document" and not self.linked_payroll_entry:
            frappe.throw(_("Payroll documents must be linked to a Payroll Entry."))
        if self.document_type == "Recruitment Document" and not self.linked_job_applicant:
            frappe.throw(_("Recruitment documents must be linked to a Job Applicant."))
        if self.document_type == "Company Document" and not self.linked_company:
            frappe.throw(_("Company documents should be linked to a Company."))

    def apply_default_confidentiality(self):
        if not self.confidentiality_level:
            self.confidentiality_level = frappe.get_single("HR Document Repository Settings").default_confidentiality_level or "Internal"

    def ensure_status_defaults(self):
        if not self.status:
            self.status = "Draft"

    def sync_expiry_status(self):
        if self.expiry_date:
            if self.expiry_date < today() and self.status not in ["Expired", "Archived"]:
                self.status = "Expired"
            elif self.status == "Active" and self.expiry_date <= add_days(today(), 30):
                self.status = "Requires Renewal"

    def create_acknowledgement_records(self):
        settings = frappe.get_single("HR Document Repository Settings")
        if not self.requires_acknowledgement or not settings.enable_acknowledgements:
            return

        employee_names = []
        if self.linked_employee:
            employee_names = [self.linked_employee]
        elif self.linked_company:
            employee_names = frappe.get_all(
                "Employee",
                filters={"company": self.linked_company, "status": "Active"},
                pluck="name",
            )

        if not employee_names:
            return

        existing = frappe.get_all(
            "HR Document Acknowledgement",
            filters={"hr_document": self.name},
            pluck="employee",
        )

        for employee in employee_names:
            if employee in existing:
                continue

            acknowledgement = frappe.new_doc("HR Document Acknowledgement")
            acknowledgement.hr_document = self.name
            acknowledgement.employee = employee
            acknowledgement.acknowledgement_status = "Pending"
            acknowledgement.insert(ignore_permissions=True)

    def get_file_doc(self):
        if not self.file:
            return None

        file_docs = frappe.get_all(
            "File",
            filters={"file_url": self.file},
            fields=["name", "file_name", "file_size", "is_private", "file_url"],
            limit_page_length=1,
        )
        return file_docs[0] if file_docs else None

    @classmethod
    def _get_user_employee(cls, user):
        return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")

    @classmethod
    def _is_manager_of(cls, linked_employee, user):
        manager = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")
        if not manager or not linked_employee:
            return False
        return frappe.db.exists("Employee", {"name": linked_employee, "reports_to": manager})

    @classmethod
    def _is_employee_in_company(cls, user, company):
        if not company:
            return False
        employee = cls._get_user_employee(user)
        if not employee:
            return False
        return frappe.db.get_value("Employee", employee, "company") == company

    @classmethod
    def get_permission_query_conditions(cls, user):
        if frappe.has_role(["System Manager", "HR Manager", "HR User", "Payroll Manager", "Payroll User"], user=user):
            return None

        employee = cls._get_user_employee(user)
        if not employee:
            return "1=0"

        company = frappe.db.get_value("Employee", employee, "company")
        conditions = [f"`tabHR Document`.linked_employee = '{frappe.db.escape(employee)}' "]
        if company:
            conditions.append(
                f"(`tabHR Document`.linked_company = '{frappe.db.escape(company)}' AND `tabHR Document`.confidentiality_level in ('Public','Internal'))"
            )

        manager = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")
        if manager:
            conditions.append(
                "(`tabHR Document`.confidentiality_level = 'Manager Only' AND `tabHR Document`.linked_employee IN ("
                "SELECT name FROM `tabEmployee` WHERE reports_to = '{0}') )".format(frappe.db.escape(manager))
            )

        return " OR ".join(conditions)

    def has_permission(self, perm):
        user = frappe.session.user
        if frappe.has_role("System Manager"):
            return True

        if self.status == "Archived" and not frappe.has_role(["HR Manager", "System Manager"]):
            return False

        if perm in ["read"]:
            if self.confidentiality_level == "HR Only":
                return frappe.has_role(["HR Manager", "HR User"])
            if self.confidentiality_level == "Payroll Only":
                return frappe.has_role(["Payroll Manager", "Payroll User"])
            if self.confidentiality_level == "Manager Only":
                return frappe.has_role(["HR Manager", "HR User", "Payroll Manager", "Payroll User"]) or self._is_manager_of(self.linked_employee, user)
            if self.confidentiality_level == "Internal":
                return frappe.has_role(["HR Manager", "HR User", "Payroll Manager", "Payroll User"]) or self._get_user_employee(user) == self.linked_employee
            if self.confidentiality_level == "Public":
                return (
                    frappe.has_role(["HR Manager", "HR User", "Payroll Manager", "Payroll User"]) or
                    self._get_user_employee(user) == self.linked_employee or
                    self._is_manager_of(self.linked_employee, user) or
                    self._is_employee_in_company(user, self.linked_company)
                )

        if perm in ["write", "create"]:
            if frappe.has_role("HR Manager"):
                return True
            if frappe.has_role("HR User"):
                return self.document_type != "Payroll Document"
            if frappe.has_role("Payroll Manager") or frappe.has_role("Payroll User"):
                return self.document_type == "Payroll Document"

        return False
