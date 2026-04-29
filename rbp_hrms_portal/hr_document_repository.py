import frappe
from frappe import _
from frappe.utils import add_days, now_datetime, today


def get_repository_settings():
    return frappe.get_single("HR Document Repository Settings")


def _get_current_employee(user=None):
    user = user or frappe.session.user
    return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")


def _get_company_for_employee(employee_name):
    return frappe.db.get_value("Employee", employee_name, "company")


def _get_employee_email(employee_name):
    if not employee_name:
        return None

    email = frappe.db.get_value("Employee", employee_name, "user_id")
    if email:
        return email

    return frappe.db.get_value("Employee", employee_name, ["personal_email", "company_email"], as_dict=True)


def _parse_reminder_days(values):
    if not values:
        return [30, 14, 7, 0]

    if isinstance(values, str):
        values = [value.strip() for value in values.split(",") if value.strip()]

    thresholds = []
    for value in values:
        try:
            thresholds.append(int(value))
        except ValueError:
            continue

    return sorted(set(thresholds), reverse=True) or [30, 14, 7, 0]


def _get_expiry_thresholds():
    settings = get_repository_settings()
    return _parse_reminder_days(settings.default_reminder_days)


def _get_document_recipient(hr_document):
    if hr_document.linked_employee:
        return frappe.db.get_value("Employee", hr_document.linked_employee, "user_id")

    if hr_document.linked_company:
        email = frappe.db.get_value("Company", hr_document.linked_company, "email_id")
        if email:
            return email

    if hr_document.uploaded_by:
        return frappe.db.get_value("User", hr_document.uploaded_by, "email")

    return None


def _update_expired_documents(today_date):
    documents = frappe.get_all(
        "HR Document",
        filters={
            "expiry_date": ["<", today_date],
            "status": ["in", ["Active", "Requires Renewal"]],
        },
        fields=["name"],
    )
    for document in documents:
        frappe.db.set_value("HR Document", document.name, "status", "Expired")


def _create_expiry_reminders(today_date, settings):
    thresholds = _get_expiry_thresholds()
    documents = frappe.get_all(
        "HR Document",
        filters={
            "expiry_date": [">=", today_date],
            "status": ["in", ["Active", "Requires Renewal"]],
        },
        fields=["name", "expiry_date", "linked_employee", "linked_company", "uploaded_by"],
    )

    for document in documents:
        for days_before in thresholds:
            reminder_date = add_days(document.expiry_date, -days_before)
            if reminder_date != today_date:
                continue

            existing = frappe.db.exists(
                "HR Document Expiry Reminder",
                {
                    "hr_document": document.name,
                    "reminder_date": reminder_date,
                },
            )
            if existing:
                continue

            recipient = _get_document_recipient(document)
            if not recipient:
                continue

            reminder = frappe.new_doc("HR Document Expiry Reminder")
            reminder.hr_document = document.name
            reminder.employee = document.linked_employee
            reminder.expiry_date = document.expiry_date
            reminder.reminder_date = reminder_date
            reminder.reminder_status = "Pending"
            reminder.recipient_email = recipient
            reminder.insert(ignore_permissions=True)


def _send_expiry_email(reminder, settings):
    document = frappe.get_doc("HR Document", reminder.hr_document)
    subject = _(
        "HR Document Expiry Reminder: {0}"
    ).format(document.document_title or document.name)

    message = settings.reminder_email_template or _(
        "A document in the HR repository is expiring on {expiry_date}.\n\n"
        "Document: {title}\n"
        "Type: {document_type}\n"
        "Status: {status}\n\n"
        "Please review the document in HR document repository."
    ).format(
        expiry_date=document.expiry_date,
        title=document.document_title,
        document_type=document.document_type,
        status=document.status,
    )

    frappe.sendmail(
        recipients=[reminder.recipient_email],
        subject=subject,
        message=message,
        reference_doctype="HR Document",
        reference_name=document.name,
    )


def _send_pending_reminders(today_date):
    settings = get_repository_settings()
    reminders = frappe.get_all(
        "HR Document Expiry Reminder",
        filters={"reminder_status": "Pending", "reminder_date": today_date},
        fields=["name", "hr_document", "recipient_email"],
    )
    for reminder_info in reminders:
        try:
            reminder = frappe.get_doc("HR Document Expiry Reminder", reminder_info.name)
            _send_expiry_email(reminder, settings)
            reminder.db_set("reminder_status", "Sent")
            reminder.db_set("sent_on", now_datetime())
        except Exception as exc:
            frappe.log_error(exc, "HR Document Expiry Reminder Failed")
            frappe.db.set_value(
                "HR Document Expiry Reminder",
                reminder_info.name,
                {
                    "reminder_status": "Failed",
                    "error_message": frappe.get_traceback(),
                },
            )


def daily_expiry_reminder_job():
    settings = get_repository_settings()
    if not settings.enable_document_repository or not settings.enable_expiry_reminders:
        return

    today_date = today()
    _update_expired_documents(today_date)
    _create_expiry_reminders(today_date, settings)
    _send_pending_reminders(today_date)


def daily_acknowledgement_overdue_job():
    settings = get_repository_settings()
    if not settings.enable_document_repository or not settings.enable_acknowledgements:
        return

    today_date = today()
    frappe.db.sql(
        """
        UPDATE `tabHR Document Acknowledgement`
        SET acknowledgement_status = 'Overdue'
        WHERE acknowledgement_status = 'Pending'
            AND acknowledgement_due_date < %s
        """,
        today_date,
    )
