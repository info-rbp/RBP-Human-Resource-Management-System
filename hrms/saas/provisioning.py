from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from hrms.saas.tenant import (
	mark_provisioned,
	mark_provisioning_failed,
	run_bench_command,
	set_branded_defaults,
	site_exists,
	update_tenant_site_config,
)


def enqueue_provisioning(tenant) -> None:
	if tenant.provisioning_state in {"Queued", "Running", "Provisioned"}:
		return

	tenant.status = "Provisioning"
	tenant.provisioning_state = "Queued"
	tenant.provisioning_error = ""
	tenant.save(ignore_permissions=True)
	frappe.db.commit()

	frappe.enqueue(
		"hrms.saas.provisioning.provision_tenant",
		queue="long",
		timeout=3600,
		job_name=f"provision-rbp-tenant-{tenant.name}",
		tenant_name=tenant.name,
	)


def _site_has_app(site_name: str, app_name: str) -> bool:
	result = run_bench_command(["--site", site_name, "list-apps"])
	apps = {line.strip().split()[0] for line in result.stdout.splitlines() if line.strip()}
	return app_name in apps


def _new_site(site_name: str) -> None:
	admin_password = frappe.generate_hash(length=24)
	root_password = frappe.conf.get("mariadb_root_password") or frappe.conf.get("db_root_password")
	if not root_password:
		frappe.throw(_("mariadb_root_password or db_root_password must be configured on the control site."))

	command = [
		"new-site",
		site_name,
		"--force",
		"--admin-password",
		admin_password,
		"--mariadb-root-password",
		root_password,
		"--no-mariadb-socket",
	]

	if frappe.conf.get("mariadb_root_username"):
		command.extend(["--mariadb-root-username", frappe.conf.get("mariadb_root_username")])

	run_bench_command(command, timeout=1800)


def _install_and_configure_site(tenant) -> None:
	if not site_exists(tenant.site_name):
		_new_site(tenant.site_name)

	if not _site_has_app(tenant.site_name, "hrms"):
		run_bench_command(["--site", tenant.site_name, "install-app", "hrms"], timeout=1800)

	run_bench_command(["--site", tenant.site_name, "set-config", "developer_mode", "0"])
	run_bench_command(
		[
			"--site",
			tenant.site_name,
			"execute",
			"frappe.db.set_single_value",
			"--args",
			'["System Settings", "disable_user_pass_login", 0]',
		]
	)
	run_bench_command(["--site", tenant.site_name, "enable-scheduler"])
	run_bench_command(
		[
			"--site",
			tenant.site_name,
			"execute",
			"hrms.saas.provisioning.configure_provisioned_site",
			"--kwargs",
			json.dumps(
				{
					"admin_email": tenant.admin_email,
					"admin_name": tenant.admin_name,
					"organization_name": tenant.organization_name,
					"tenant_slug": tenant.tenant_slug,
					"control_site": frappe.local.site,
				}
			),
		]
	)
	run_bench_command(["--site", tenant.site_name, "clear-cache"])


def provision_tenant(tenant_name: str) -> None:
	tenant = frappe.get_doc("RBP Tenant", tenant_name)
	tenant.status = "Provisioning"
	tenant.provisioning_state = "Running"
	tenant.provisioning_started_on = now_datetime()
	tenant.provisioning_error = ""
	tenant.save(ignore_permissions=True)
	frappe.db.commit()

	try:
		_install_and_configure_site(tenant)
		mark_provisioned(tenant)
	except Exception as exc:
		mark_provisioning_failed(tenant, str(exc))
		raise


def configure_provisioned_site(
	admin_email: str,
	admin_name: str,
	organization_name: str,
	tenant_slug: str,
	control_site: str,
) -> None:
	frappe.db.set_single_value("System Settings", "disable_user_pass_login", 0)
	set_branded_defaults()

	parts = (admin_name or admin_email).strip().split()
	first_name = parts[0] if parts else admin_email
	last_name = " ".join(parts[1:]) if len(parts) > 1 else ""

	if frappe.db.exists("User", admin_email):
		user = frappe.get_doc("User", admin_email)
		user.enabled = 1
		user.user_type = "System User"
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": admin_email,
				"first_name": first_name,
				"last_name": last_name,
				"enabled": 1,
				"user_type": "System User",
				"send_welcome_email": 1,
			}
		)

	existing_roles = {role.role for role in user.roles}
	for role in ("System Manager", "HR Manager", "HR User"):
		if frappe.db.exists("Role", role) and role not in existing_roles:
			user.append("roles", {"role": role})

	user.flags.ignore_permissions = True
	user.save(ignore_permissions=True)

	frappe.db.set_default("company_name", organization_name)
	frappe.db.set_default("rbp_tenant_slug", tenant_slug)
	frappe.db.set_default("control_site", control_site)
	frappe.db.commit()


def provision_existing_site(tenant_name: str) -> None:
	tenant = frappe.get_doc("RBP Tenant", tenant_name)
	if not site_exists(tenant.site_name):
		frappe.throw(_("Tenant site does not exist."))

	update_tenant_site_config(tenant)
	mark_provisioned(tenant)

