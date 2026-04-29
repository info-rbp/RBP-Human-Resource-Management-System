import frappe
from frappe import _
from frappe.utils import now_datetime

import os
import re
import json
import secrets
import subprocess

PROVISIONING_STATUSES = [
    "Not Started",
    "Queued",
    "In Progress",
    "Completed",
    "Failed",
    "Suspended",
]
DEFAULT_CLIENT_SITE_ROLES = ["HR Manager", "Employee"]


class ProvisioningError(Exception):
    pass


def _get_settings():
    settings = frappe.get_single("RBP HRMS Subscription Settings")
    if not settings.enable_auto_site_provisioning:
        frappe.throw(_("Automatic site provisioning is disabled."))
    if not settings.base_domain:
        frappe.throw(_("Base domain is required for tenant site provisioning."))
    if not settings.mariadb_root_password:
        frappe.throw(_("MariaDB root password is required for tenant site provisioning."))
    return settings


def _bench_root():
    site_path = frappe.get_site_path()
    bench_root = os.path.abspath(os.path.join(site_path, "..", ".."))
    if not os.path.isdir(bench_root):
        frappe.throw(_("Unable to determine bench root from current site path."))
    return bench_root


def _bench_command():
    return os.environ.get("BENCH_PATH", "bench")


def _run_bench_command(args, signup=None):
    bench = _bench_command()
    bench_root = _bench_root()
    process = subprocess.run(
        [bench] + args,
        cwd=bench_root,
        capture_output=True,
        text=True,
        check=False,
    )

    output = process.stdout.strip() + "\n" + process.stderr.strip()
    output = output.strip()

    if signup:
        frappe.logger("rbp_hrms_portal").info(
            f"Provisioning command {' '.join(args)} for signup={signup.name}: {output}"
        )

    if process.returncode != 0:
        raise ProvisioningError(f"Bench command failed: {output}")

    return output


def _sanitize_company_name(company_name):
    site_name = company_name.strip().lower()
    site_name = re.sub(r"[^a-z0-9\s\-\.]+", "", site_name)
    site_name = re.sub(r"[\s_]+", "-", site_name)
    site_name = re.sub(r"-{2,}", "-", site_name)
    site_name = site_name.strip("-.")
    return site_name


def validate_site_name(site_name):
    if not site_name or not isinstance(site_name, str):
        frappe.throw(_("Site name must be a non-empty string."))

    if len(site_name) > 255:
        frappe.throw(_("Site name is too long."))

    if ".." in site_name or "-." in site_name or ".-" in site_name or "--" in site_name:
        frappe.throw(_("Site name contains invalid separators."))

    if not re.match(r"^[a-z0-9](?:[a-z0-9\-\.]*[a-z0-9])?$", site_name):
        frappe.throw(
            _(
                "Site name may only contain lowercase letters, numbers, dashes, and dots," 
                " and must start and end with an alphanumeric character."
            )
        )

    return True


def site_exists(site_name):
    if site_name in frappe.get_sites():
        return True

    site_path = os.path.join(_bench_root(), site_name)
    return os.path.isdir(site_path)


def generate_site_name(company_name, site_name_prefix=None, base_domain=None):
    if not company_name:
        frappe.throw(_("Company name is required to generate a client site name."))

    settings = frappe.get_single("RBP HRMS Subscription Settings")
    site_name_prefix = site_name_prefix if site_name_prefix is not None else settings.site_name_prefix
    base_domain = base_domain if base_domain is not None else settings.base_domain

    slug = _sanitize_company_name(company_name)
    if not slug:
        frappe.throw(_("Unable to generate a valid site name from company name."))

    if site_name_prefix:
        slug = f"{_sanitize_company_name(site_name_prefix)}-{slug}"

    candidate = f"{slug}.{base_domain}" if base_domain else slug
    validate_site_name(candidate)

    final_site_name = candidate
    suffix = 1
    while site_exists(final_site_name):
        final_site_name = f"{slug}-{suffix}.{base_domain}" if base_domain else f"{slug}-{suffix}"
        suffix += 1
        validate_site_name(final_site_name)

    return final_site_name


def get_site_url(site_name):
    return f"https://{site_name}"


def execute_site_command(site_name, method, args=None, kwargs=None, signup=None):
    command = ["--site", site_name, "execute", method]
    if args is not None:
        command.extend(["--args", json.dumps(args)])
    if kwargs is not None:
        command.extend(["--kwargs", json.dumps(kwargs)])
    return _run_bench_command(command, signup=signup)


def install_required_apps(site_name, signup=None):
    for app in ["erpnext", "hrms", "rbp_hrms_portal"]:
        _run_bench_command(["--site", site_name, "install-app", app], signup=signup)
    _run_bench_command(["--site", site_name, "migrate"], signup=signup)


def create_client_admin(site_name, signup):
    settings = frappe.get_single("RBP HRMS Subscription Settings")
    roles = [r for r in DEFAULT_CLIENT_SITE_ROLES if r]
    if settings.default_client_admin_role:
        roles.insert(0, settings.default_client_admin_role)

    execute_site_command(
        site_name,
        "rbp_hrms_portal.provisioning.site_manager.create_client_admin_user",
        args=[signup.email, signup.full_name, roles],
        signup=signup,
    )

    signup.db_set({
        "admin_user_created": 1,
        "client_admin_email": signup.email,
    })


def mark_site_provisioned(signup_name, site_name, site_url):
    signup = frappe.get_doc("RBP HRMS Signup", signup_name)
    signup.db_set(
        {
            "site_name": site_name,
            "site_url": site_url,
            "provisioning_status": "Completed",
            "provisioning_completed_on": now_datetime(),
            "provisioning_error": "",
        }
    )


def _set_provisioning_state(signup, status, error=None):
    changes = {
        "provisioning_status": status,
        "provisioning_error": error or "",
    }
    if status == "Queued":
        changes["provisioning_started_on"] = now_datetime()
    if status in ("Completed", "Failed", "Suspended"):
        changes["provisioning_completed_on"] = now_datetime()
    signup.db_set(changes)


def create_client_site(signup_name):
    signup = frappe.get_doc("RBP HRMS Signup", signup_name)
    settings = _get_settings()

    if signup.status not in ("Active", "Checkout Created"):
        frappe.throw(_("Site provisioning can only begin for active or checkout-created signups."))

    if signup.provisioning_status == "Completed" and signup.site_name and site_exists(signup.site_name):
        return

    if signup.site_name:
        validate_site_name(signup.site_name)
        if site_exists(signup.site_name) and signup.provisioning_status != "Completed":
            mark_site_provisioned(signup.name, signup.site_name, get_site_url(signup.site_name))
            return

    site_name = signup.site_name or generate_site_name(signup.company_name)
    validate_site_name(site_name)
    if site_exists(site_name) and signup.site_name != site_name:
        raise ProvisioningError(_(f"Site name {site_name} is already in use."))

    _set_provisioning_state(signup, "Queued")
    signup.db_set({"site_name": site_name})

    try:
        _set_provisioning_state(signup, "In Progress")

        admin_password = secrets.token_urlsafe(20)
        _run_bench_command(
            [
                "new-site",
                site_name,
                "--admin-password",
                admin_password,
                "--mariadb-root-password",
                settings.mariadb_root_password,
            ],
            signup=signup,
        )

        install_required_apps(site_name, signup=signup)
        create_client_admin(site_name, signup)
        mark_site_provisioned(signup.name, site_name, get_site_url(site_name))
    except Exception as error:
        _set_provisioning_state(signup, "Failed", error=str(error))
        frappe.log_error(error, "RBP HRMS Site Provisioning Error")
        raise


def enqueue_provision_site(signup_name):
    signup = frappe.get_doc("RBP HRMS Signup", signup_name)
    if signup.provisioning_status == "Completed" and signup.site_name:
        return

    settings = frappe.get_single("RBP HRMS Subscription Settings")
    _set_provisioning_state(signup, "Queued")

    if settings.provisioning_worker_enabled:
        frappe.enqueue(
            "rbp_hrms_portal.provisioning.site_manager.create_client_site",
            queue="long",
            timeout=3600,
            signup_name=signup_name,
        )
    else:
        create_client_site(signup_name)


def suspend_client_site(signup_name, reason=None):
    signup = frappe.get_doc("RBP HRMS Signup", signup_name)
    if not signup.site_name:
        frappe.throw(_("Cannot suspend client site before a tenant site has been provisioned."))

    settings = frappe.get_single("RBP HRMS Subscription Settings")
    if settings.disable_site_on_suspend:
        execute_site_command(signup.site_name, "rbp_hrms_portal.provisioning.site_manager.set_site_suspended", args=[True], signup=signup)
    else:
        execute_site_command(signup.site_name, "rbp_hrms_portal.provisioning.site_manager.disable_client_users", signup=signup)

    signup.db_set(
        {
            "provisioning_status": "Suspended",
            "provisioning_error": reason or "Tenant access suspended.",
        }
    )


def reactivate_client_site(signup_name):
    signup = frappe.get_doc("RBP HRMS Signup", signup_name)
    if not signup.site_name:
        frappe.throw(_("Cannot reactivate client site before a tenant site has been provisioned."))

    settings = frappe.get_single("RBP HRMS Subscription Settings")
    if settings.disable_site_on_suspend:
        execute_site_command(signup.site_name, "rbp_hrms_portal.provisioning.site_manager.set_site_suspended", args=[False], signup=signup)
    else:
        execute_site_command(signup.site_name, "rbp_hrms_portal.provisioning.site_manager.enable_client_users", signup=signup)

    signup.db_set(
        {
            "provisioning_status": "Completed",
            "provisioning_error": "",
        }
    )


@frappe.whitelist()
def request_provision_site(signup_name):
    _assert_system_manager()
    enqueue_provision_site(signup_name)


@frappe.whitelist()
def retry_provisioning(signup_name):
    _assert_system_manager()
    enqueue_provision_site(signup_name)


@frappe.whitelist()
def suspend_site(signup_name):
    _assert_system_manager()
    suspend_client_site(signup_name)


@frappe.whitelist()
def reactivate_site(signup_name):
    _assert_system_manager()
    reactivate_client_site(signup_name)


def _assert_system_manager():
    if not frappe.has_role("System Manager"):
        frappe.throw(_("Only System Manager users can manage tenant provisioning."), frappe.PermissionError)


# Site-level helper methods executed inside the target tenant site.
@frappe.whitelist()
def create_client_admin_user(email, full_name, roles=None):
    if not email:
        frappe.throw(_("Client admin email is required."))

    if roles is None:
        roles = []

    if isinstance(roles, str):
        roles = json.loads(roles)

    if frappe.db.exists("User", email):
        user = frappe.get_doc("User", email)
    else:
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": full_name or email.split("@")[0],
                "enabled": 1,
                "user_type": "System User",
                "new_password": secrets.token_urlsafe(20),
                "send_welcome_email": 1,
            }
        )
        user.insert(ignore_permissions=True)

    user.enabled = 1
    user.save(ignore_permissions=True)
    if roles:
        user.add_roles(*roles)
    return {"email": user.email}


@frappe.whitelist()
def disable_client_users():
    enabled_users = frappe.get_all(
        "User",
        filters={"enabled": 1, "user_type": "System User"},
        fields=["name"],
    )
    for record in enabled_users:
        if record.name == "Administrator":
            continue
        frappe.db.set_value("User", record.name, "enabled", 0)
    frappe.db.commit()


@frappe.whitelist()
def enable_client_users():
    disabled_users = frappe.get_all(
        "User",
        filters={"enabled": 0, "user_type": "System User"},
        fields=["name"],
    )
    for record in disabled_users:
        frappe.db.set_value("User", record.name, "enabled", 1)
    frappe.db.commit()


@frappe.whitelist()
def set_site_suspended(enabled):
    config_path = frappe.get_site_path("site_config.json")
    config = {}
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as infile:
            try:
                config = json.load(infile)
            except json.JSONDecodeError:
                config = {}

    config["maintenance_mode"] = bool(enabled)
    with open(config_path, "w", encoding="utf-8") as outfile:
        json.dump(config, outfile, indent=2)
