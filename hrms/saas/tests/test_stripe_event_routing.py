from __future__ import annotations

import unittest
from unittest.mock import patch

from hrms.saas import stripe as stripe_events


class TestStripeEventRouting(unittest.TestCase):
	def test_checkout_session_completed_routes_to_checkout_handler(self):
		event = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_test"}}}

		with patch.object(stripe_events, "_handle_checkout_completed", return_value="tenant") as handler:
			self.assertEqual(stripe_events.handle_event(event), "tenant")

		handler.assert_called_once_with({"id": "cs_test"})

	def test_invoice_paid_routes_to_invoice_paid_handler(self):
		event = {"type": "invoice.paid", "data": {"object": {"id": "in_test"}}}

		with patch.object(stripe_events, "_handle_invoice_paid", return_value="tenant") as handler:
			self.assertEqual(stripe_events.handle_event(event), "tenant")

		handler.assert_called_once_with({"id": "in_test"})

	def test_invoice_payment_failed_routes_to_failed_payment_handler(self):
		event = {"type": "invoice.payment_failed", "data": {"object": {"id": "in_test"}}}

		with patch.object(stripe_events, "_handle_invoice_payment_failed", return_value="tenant") as handler:
			self.assertEqual(stripe_events.handle_event(event), "tenant")

		handler.assert_called_once_with({"id": "in_test"})

	def test_subscription_deleted_marks_canceled_after_subscription_handler(self):
		event = {"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_test"}}}
		tenant = type("Tenant", (), {})()

		with (
			patch.object(stripe_events, "_handle_subscription", return_value=tenant) as handler,
			patch.object(stripe_events, "set_tenant_status") as set_status,
		):
			self.assertIs(stripe_events.handle_event(event), tenant)

		handler.assert_called_once_with({"id": "sub_test"})
		set_status.assert_called_once_with(tenant, "Canceled", reason="Stripe subscription was deleted.")

	def test_unknown_event_is_ignored(self):
		event = {"type": "customer.created", "data": {"object": {"id": "cus_test"}}}
		self.assertIsNone(stripe_events.handle_event(event))
