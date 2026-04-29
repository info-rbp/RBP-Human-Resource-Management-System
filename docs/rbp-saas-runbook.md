# RBP HRMS SaaS Runbook

This runbook covers the work needed to finish and operate the RBP HRMS multi-tenant SaaS build. The application package remains `hrms`; tenant isolation is provided by Frappe sites/databases.

## Frappe Framework Source

RBP HRMS uses the Remote Business Partner Frappe Framework fork:

```sh
FRAPPE_REPO_URL=https://github.com/info-rbp/frappeframework.git
FRAPPE_BRANCH=develop
```

Fresh Docker benches use these values during `bench init`. Existing benches skip `bench init`, so recreate the bench or repoint `apps/frappe` manually when changing Frappe source:

```sh
cd /home/frappe/frappe-bench/apps/frappe
git remote set-url upstream https://github.com/info-rbp/frappeframework.git
git fetch upstream develop
git checkout develop
git pull upstream develop
cd /home/frappe/frappe-bench
bench setup requirements
bench build --app frappe
bench restart
```

## Required Configuration

Set these in `sites/common_site_config.json` or the control site's `site_config.json`:

```sh
bench set-config -g control_site app.rbphrms.com
bench set-config -g base_domain rbphrms.com
bench set-config -g billing_grace_days 7
bench set-config -g mariadb_root_password '<root-password>'
bench set-config -g stripe_secret_key 'sk_live_or_test_...'
bench set-config -g stripe_webhook_secret 'whsec_...'
bench set-config -g stripe_base_price_id 'price_...'
bench set-config -g stripe_extra_employee_price_id 'price_...'
bench set-config -g rbp_terms_url 'https://remotebusinesspartner.com/terms'
bench set-config -g rbp_privacy_url 'https://remotebusinesspartner.com/privacy'
bench set-config -g rbp_support_url 'https://remotebusinesspartner.com'
```

`stripe_extra_employee_price_id` is optional. If it is omitted, active employee counts are still reconciled but no extra employee subscription item is created.

## Production Deployment

1. Point DNS for the control site and wildcard tenants to the bench/VPS:
   - `app.rbphrms.com`
   - `*.rbphrms.com`
2. Install the app and migrate the control site:
   ```sh
   bench --site app.rbphrms.com install-app hrms
   bench --site app.rbphrms.com migrate
   bench --site app.rbphrms.com enable-scheduler
   ```
3. Verify these DocTypes exist on the control site:
   - `RBP Tenant`
   - `RBP Billing Plan`
   - `Stripe Webhook Event`
4. Create or confirm the default `RBP Billing Plan`.
5. Start workers and scheduler for the bench. Provisioning uses the long queue.
6. Build frontend assets during deployment:
   ```sh
   yarn install --frozen-lockfile
   yarn build
   bench build --app hrms
   bench restart
   ```

Generated PWA and roster assets are intentionally ignored by git and should be produced by the deployment pipeline.

## Stripe Setup

Use Stripe Billing with Checkout Sessions in `subscription` mode and Stripe Customer Portal for self-service billing.

1. Create a recurring base Price for the launch plan.
2. Optionally create a recurring extra-employee Price.
3. Enable Customer Portal in the Stripe Dashboard.
4. Add a webhook endpoint:
   ```text
   https://app.rbphrms.com/api/method/hrms.saas.stripe.webhook
   ```
5. Subscribe the endpoint to:
   - `checkout.session.completed`
   - `invoice.paid`
   - `invoice.payment_failed`
   - `customer.subscription.created`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`

For local testing:

```sh
stripe listen --forward-to http://hrms.localhost:8000/api/method/hrms.saas.stripe.webhook
```

Copy the emitted `whsec_...` value into `stripe_webhook_secret`.

## Validation Checklist

Run this before release:

1. Confirm the Frappe fork is reachable: `git ls-remote --heads https://github.com/info-rbp/frappeframework.git`.
2. Confirm the bench source: `git -C apps/frappe remote -v` points at `info-rbp/frappeframework`.
3. Open `/signup` on the control site and create a tenant.
4. Complete Stripe Checkout in test mode.
5. Confirm `Stripe Webhook Event` records the event as `Processed`.
6. Confirm the `RBP Tenant` moves through checkout/provisioning to `Active`.
7. Confirm the tenant site is created and has `hrms` installed.
8. Log in as the tenant admin and open the PWA/mobile route.
9. Create employee data in two tenant sites and confirm isolation.
10. Trigger `invoice.payment_failed` and confirm `Grace`.
11. Move grace past expiry and run `hrms.saas.billing.suspend_expired_grace_periods`; confirm normal users are blocked and System Managers can recover billing.
12. Open Settings in the PWA and confirm Customer Portal redirects for a System Manager.

## Known Launch Notes

- A real bench environment is required to validate provisioning because it shells out to `bench new-site`, `install-app`, and `set-config`.
- `ruff` and full Frappe tests require a bench Python environment with Frappe dependencies.
- Locale files have been whitelabel-cleaned for the known old brand strings, but translators should review them before broad multilingual launch.
- Internal component filenames may still contain `FrappeHRLogo` for import compatibility; visible UI uses RBP HRMS assets.
