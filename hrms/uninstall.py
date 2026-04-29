import click

from hrms.setup import before_uninstall as remove_custom_fields


def before_uninstall():
	try:
		print("Removing customizations created by the RBP HRMS app...")
		remove_custom_fields()

	except Exception as e:
		BUG_REPORT_URL = "https://remotebusinesspartner.com"
		click.secho(
			"Removing Customizations for RBP HRMS failed due to an error."
			" Please try again or"
			f" report the issue on {BUG_REPORT_URL} if not resolved.",
			fg="bright_red",
		)
		raise e

	click.secho("RBP HRMS app customizations have been removed successfully...", fg="green")
