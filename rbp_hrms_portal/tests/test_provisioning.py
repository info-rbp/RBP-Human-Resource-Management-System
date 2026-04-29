import frappe
import unittest
from unittest.mock import patch

from rbp_hrms_portal.provisioning.site_manager import (
    generate_site_name,
    validate_site_name,
)


class TestSiteProvisioning(unittest.TestCase):
    def test_generate_site_name_with_prefix_and_domain(self):
        site_name = generate_site_name(
            "Acme Plumbing",
            site_name_prefix="client",
            base_domain="rbp-hrms.com",
        )
        self.assertEqual(site_name, "client-acme-plumbing.rbp-hrms.com")

    def test_validate_site_name_accepts_valid_name(self):
        self.assertTrue(validate_site_name("acme-plumbing.rbp-hrms.com"))

    def test_validate_site_name_rejects_invalid_name(self):
        with self.assertRaises(frappe.ValidationError):
            validate_site_name("Acme Plumbing")

    @patch("rbp_hrms_portal.provisioning.site_manager.site_exists", return_value=True)
    def test_generate_site_name_appends_suffix_for_duplicate(self, mock_exists):
        site_name = generate_site_name(
            "Acme Plumbing",
            site_name_prefix="client",
            base_domain="rbp-hrms.com",
        )
        self.assertEqual(site_name, "client-acme-plumbing-1.rbp-hrms.com")
