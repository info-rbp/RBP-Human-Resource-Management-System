from __future__ import annotations

import unittest

from hrms.saas.tenant import is_billing_status_suspended, normalize_slug, validate_slug_value


class TestTenantUtils(unittest.TestCase):
	def test_normalize_slug(self):
		self.assertEqual(normalize_slug("  Acme-Team  "), "acme-team")

	def test_validate_slug_rejects_reserved_values(self):
		is_valid, error = validate_slug_value("signup", throw=False)
		self.assertFalse(is_valid)
		self.assertTrue(error)

	def test_validate_slug_accepts_dns_safe_values(self):
		is_valid, error = validate_slug_value("acme-team-1", throw=False)
		self.assertTrue(is_valid)
		self.assertFalse(error)

	def test_grace_status_is_suspended_after_grace_date(self):
		self.assertTrue(is_billing_status_suspended("Grace", "2000-01-01"))

	def test_active_status_is_not_suspended(self):
		self.assertFalse(is_billing_status_suspended("Active"))

