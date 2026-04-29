#!/usr/bin/env bash

set -euo pipefail

export PATH="${NVM_DIR:-}/versions/node/v${NODE_VERSION_DEVELOP:-}/bin/:${PATH}"

FRAPPE_REPO_URL="${FRAPPE_REPO_URL:-https://github.com/info-rbp/frappeframework.git}"
FRAPPE_BRANCH="${FRAPPE_BRANCH:-develop}"
SITES="${SITES:-hrms.localhost}"
CONTROL_SITE="${CONTROL_SITE:-}"
BASE_DOMAIN="${BASE_DOMAIN:-localhost}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"
MARIADB_ROOT_PASSWORD="${MARIADB_ROOT_PASSWORD:-123}"
BILLING_GRACE_DAYS="${BILLING_GRACE_DAYS:-7}"
STRIPE_SECRET_KEY="${STRIPE_SECRET_KEY:-}"
STRIPE_WEBHOOK_SECRET="${STRIPE_WEBHOOK_SECRET:-}"
STRIPE_BASE_PRICE_ID="${STRIPE_BASE_PRICE_ID:-}"
STRIPE_EXTRA_EMPLOYEE_PRICE_ID="${STRIPE_EXTRA_EMPLOYEE_PRICE_ID:-}"
RBP_TERMS_URL="${RBP_TERMS_URL:-}"
RBP_PRIVACY_URL="${RBP_PRIVACY_URL:-}"
RBP_SUPPORT_URL="${RBP_SUPPORT_URL:-https://remotebusinesspartner.com}"

cd /home/frappe

setup_bench() {
	if [ -d "/home/frappe/frappe-bench/apps/frappe" ]; then
		echo "Bench already exists, skipping init"
		echo "Existing apps/frappe will be reused. Recreate the bench or repoint apps/frappe manually to change Frappe source."
		cd frappe-bench
		return
	fi

	echo "Creating new bench..."
	bench init \
		--skip-redis-config-generation \
		--frappe-path "$FRAPPE_REPO_URL" \
		--frappe-branch "$FRAPPE_BRANCH" \
		frappe-bench

	cd frappe-bench

	# Use containers instead of localhost.
	bench set-mariadb-host mariadb
	bench set-redis-cache-host redis://redis:6379
	bench set-redis-queue-host redis://redis:6379
	bench set-redis-socketio-host redis://redis:6379

	# Remove redis and watch from Procfile because docker-compose owns redis and
	# the frontend can be run separately with yarn dev-pwa during development.
	sed -i '/redis/d' ./Procfile
	sed -i '/watch/d' ./Procfile
}

ensure_apps() {
	if [ ! -e "apps/erpnext" ]; then
		bench get-app erpnext
	fi

	if [ ! -e "apps/hrms" ]; then
		bench get-app /workspace
	fi
}

install_hrms() {
	local site="$1"

	if bench --site "$site" list-apps | awk '{print $1}' | grep -qx "hrms"; then
		echo "HRMS already installed on ${site}"
		return
	fi

	bench --site "$site" install-app hrms
}

configure_site() {
	local site="$1"

	bench --site "$site" set-config control_site "$CONTROL_SITE"
	bench --site "$site" set-config base_domain "$BASE_DOMAIN"
	bench --site "$site" set-config billing_grace_days "$BILLING_GRACE_DAYS"
	bench --site "$site" set-config mariadb_root_password "$MARIADB_ROOT_PASSWORD"
	bench --site "$site" set-config developer_mode 1
	bench --site "$site" execute frappe.db.set_single_value --args '["System Settings", "disable_user_pass_login", 0]'
	bench --site "$site" enable-scheduler
	bench --site "$site" clear-cache
}

configure_common_saas_settings() {
	bench set-config -g control_site "$CONTROL_SITE"
	bench set-config -g base_domain "$BASE_DOMAIN"
	bench set-config -g billing_grace_days "$BILLING_GRACE_DAYS"
	bench set-config -g mariadb_root_password "$MARIADB_ROOT_PASSWORD"

	if [ -n "$STRIPE_SECRET_KEY" ]; then
		bench set-config -g stripe_secret_key "$STRIPE_SECRET_KEY"
	fi
	if [ -n "$STRIPE_WEBHOOK_SECRET" ]; then
		bench set-config -g stripe_webhook_secret "$STRIPE_WEBHOOK_SECRET"
	fi
	if [ -n "$STRIPE_BASE_PRICE_ID" ]; then
		bench set-config -g stripe_base_price_id "$STRIPE_BASE_PRICE_ID"
	fi
	if [ -n "$STRIPE_EXTRA_EMPLOYEE_PRICE_ID" ]; then
		bench set-config -g stripe_extra_employee_price_id "$STRIPE_EXTRA_EMPLOYEE_PRICE_ID"
	fi
	if [ -n "$RBP_TERMS_URL" ]; then
		bench set-config -g rbp_terms_url "$RBP_TERMS_URL"
	fi
	if [ -n "$RBP_PRIVACY_URL" ]; then
		bench set-config -g rbp_privacy_url "$RBP_PRIVACY_URL"
	fi
	if [ -n "$RBP_SUPPORT_URL" ]; then
		bench set-config -g rbp_support_url "$RBP_SUPPORT_URL"
	fi
}

create_or_update_site() {
	local site="$1"

	if [ -d "sites/${site}" ]; then
		echo "Site ${site} already exists, updating configuration"
	else
		echo "Creating site ${site}"
		bench new-site "$site" \
			--force \
			--mariadb-root-password "$MARIADB_ROOT_PASSWORD" \
			--admin-password "$ADMIN_PASSWORD" \
			--no-mariadb-socket
	fi

	install_hrms "$site"
	configure_site "$site"
}

setup_bench
ensure_apps

IFS=',' read -ra SITE_LIST <<< "$SITES"
first_site=""

for raw_site in "${SITE_LIST[@]}"; do
	site="${raw_site//[[:space:]]/}"
	if [ -z "$site" ]; then
		continue
	fi

	if [ -z "$first_site" ]; then
		first_site="$site"
		if [ -z "$CONTROL_SITE" ]; then
			CONTROL_SITE="$site"
		fi
	fi

	configure_common_saas_settings
	create_or_update_site "$site"
done

if [ -z "$first_site" ]; then
	echo "No sites configured. Set SITES to at least one site name."
	exit 1
fi

bench use "$first_site"
bench start
