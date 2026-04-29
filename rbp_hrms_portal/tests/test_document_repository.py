import frappe
import unittest
from unittest.mock import patch

from rbp_hrms_portal.api import document_repository
from rbp_hrms_portal.hr_document_repository import _parse_reminder_days


class TestHRDocumentRepository(unittest.TestCase):
    def test_parse_reminder_days_returns_defaults_when_empty(self):
        self.assertEqual(_parse_reminder_days(""), [30, 14, 7, 0])

    def test_parse_reminder_days_parses_comma_separated_values(self):
        self.assertEqual(_parse_reminder_days("14,7,0"), [14, 7, 0])

    @patch("rbp_hrms_portal.api.document_repository._validate_user_is_employee")
    @patch("rbp_hrms_portal.api.document_repository.frappe.get_doc")
    def test_acknowledge_document_checks_permission(self, patched_get_doc, patched_validate_employee):
        patched_validate_employee.return_value = "EMP-0001"
        patched_get_doc.side_effect = frappe.PermissionError

        with self.assertRaises(frappe.PermissionError):
            document_repository.acknowledge_document("invalid-doc")
