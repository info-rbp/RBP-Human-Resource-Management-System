import frappe
from frappe import _
from frappe.utils import now_datetime


def _get_employee_for_user(user=None):
    user = user or frappe.session.user
    return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")


def _validate_user_is_employee():
    employee = _get_employee_for_user()
    if not employee:
        frappe.throw(_("Current user does not have an active Employee record."), frappe.PermissionError)
    return employee


def _get_secure_file_url(file_doc):
    if not file_doc:
        return None
    return frappe.utils.get_url(file_doc.file_url)


def _get_file_doc(file_url):
    return frappe.get_all(
        "File",
        filters={"file_url": file_url},
        fields=["name", "file_url", "file_name", "file_size", "is_private"],
        limit_page_length=1,
    )


def _ensure_hr_repository_enabled():
    settings = frappe.get_single("HR Document Repository Settings")
    if not settings.enable_document_repository:
        frappe.throw(_("HR Document Repository is disabled."), frappe.ValidationError)


def _load_document(hr_document):
    document = frappe.get_doc("HR Document", hr_document)
    if not document.has_permission("read"):
        frappe.throw(_("You do not have permission to access this document."), frappe.PermissionError)
    return document


def _load_acknowledgement(hr_document, employee):
    acknowledgement = frappe.get_all(
        "HR Document Acknowledgement",
        filters={"hr_document": hr_document, "employee": employee},
        fields=["name"],
        limit_page_length=1,
    )
    return acknowledgement and acknowledgement[0].name

@frappe.whitelist()
def get_my_documents():
    _ensure_hr_repository_enabled()
    employee = _validate_user_is_employee()

    documents = frappe.get_all(
        "HR Document",
        fields=[
            "name",
            "document_title",
            "document_type",
            "document_category",
            "linked_employee",
            "linked_company",
            "expiry_date",
            "status",
            "confidentiality_level",
            "requires_acknowledgement",
            "acknowledgement_due_date",
            "current_version",
        ],
        order_by="modified desc",
    )

    results = []
    for values in documents:
        document = frappe.get_doc("HR Document", values.name)
        if not document.has_permission("read"):
            continue

        file_doc = document.get_file_doc()
        acknowledgement_name = _load_acknowledgement(values.name, employee)
        acknowledgement = None
        if acknowledgement_name:
            ack_doc = frappe.get_doc("HR Document Acknowledgement", acknowledgement_name)
            acknowledgement = {
                "status": ack_doc.acknowledgement_status,
                "acknowledged_on": ack_doc.acknowledged_on,
                "notes": ack_doc.acknowledgement_notes,
            }

        results.append(
            {
                "name": document.name,
                "document_title": document.document_title,
                "document_type": document.document_type,
                "document_category": document.document_category,
                "linked_employee": document.linked_employee,
                "linked_company": document.linked_company,
                "expiry_date": document.expiry_date,
                "status": document.status,
                "confidentiality_level": document.confidentiality_level,
                "requires_acknowledgement": document.requires_acknowledgement,
                "acknowledgement_due_date": document.acknowledgement_due_date,
                "acknowledgement": acknowledgement,
                "file_url": _get_secure_file_url(file_doc[0]) if file_doc else None,
                "file_name": file_doc[0].file_name if file_doc else None,
                "current_version": document.current_version,
            }
        )

    return {"documents": results}

@frappe.whitelist()
def acknowledge_document(hr_document, acknowledgement_notes=None):
    _ensure_hr_repository_enabled()
    employee = _validate_user_is_employee()
    document = _load_document(hr_document)

    acknowledgement_name = _load_acknowledgement(hr_document, employee)
    if not acknowledgement_name:
        frappe.throw(_("No acknowledgement record found for this document."), frappe.ValidationError)

    acknowledgement = frappe.get_doc("HR Document Acknowledgement", acknowledgement_name)
    if acknowledgement.acknowledgement_status == "Acknowledged":
        frappe.throw(_("Document has already been acknowledged."), frappe.ValidationError)

    acknowledgement.acknowledged_by = frappe.session.user
    acknowledgement.acknowledged_on = now_datetime()
    acknowledgement.acknowledgement_status = "Acknowledged"
    acknowledgement.acknowledgement_notes = acknowledgement_notes
    acknowledgement.save(ignore_permissions=True)

    return {"status": "Acknowledged"}

@frappe.whitelist()
def upload_new_version(hr_document, file, change_notes=None):
    _ensure_hr_repository_enabled()
    document = frappe.get_doc("HR Document", hr_document)
    if not document.has_permission("write"):
        frappe.throw(_("You do not have permission to update this document."), frappe.PermissionError)

    version = frappe.new_doc("HR Document Version")
    version.hr_document = document.name
    version.file = file
    version.change_notes = change_notes
    version.is_current_version = 1
    version.insert(ignore_permissions=True)

    document.current_version = version.name
    document.save(ignore_permissions=True)

    return {"status": "success", "version": version.name}

@frappe.whitelist()
def archive_document(hr_document):
    _ensure_hr_repository_enabled()
    document = frappe.get_doc("HR Document", hr_document)
    if not frappe.has_role("HR Manager") and not frappe.has_role("System Manager"):
        frappe.throw(_("Only HR Manager may archive documents."), frappe.PermissionError)

    document.status = "Archived"
    document.save(ignore_permissions=True)
    return {"status": "archived"}
