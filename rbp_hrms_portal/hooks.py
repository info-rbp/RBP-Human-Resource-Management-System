app_name = "rbp_hrms_portal"
app_title = "RBP HRMS Portal"
app_publisher = "Remote Business Partner"
app_description = "A public-facing SaaS landing layer for RBP HRMS."
app_email = "support@remotebusinesspartner.com"
app_license = "GNU General Public License (v3)"
app_icon = "octicon octicon-rocket"
app_color = "#005b96"
app_version = "0.0.1"

required_apps = ["hrms"]

# Website
web_include_css = "/assets/rbp_hrms_portal/css/portal.css"
web_include_js = "/assets/rbp_hrms_portal/js/signup.js"

# Desk custom script for HR Document doctype
doctype_js = {"HR Document": "public/js/hr_document.js"}

scheduler_events = {
    "daily": [
        "rbp_hrms_portal.hr_document_repository.daily_expiry_reminder_job",
        "rbp_hrms_portal.hr_document_repository.daily_acknowledgement_overdue_job",
    ]
}

fixtures = ["Report"]
