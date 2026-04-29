frappe.ui.form.on("RBP HRMS Signup", {
    refresh(frm) {
        if (!frappe.user.has_role("System Manager")) {
            return;
        }

        if (frm.doc.status === "Active" && frm.doc.provisioning_status !== "Completed") {
            frm.add_custom_button("Provision Site", () => {
                frappe.confirm(
                    "Provisioning a tenant site will create a new Frappe site for this client. Continue?",
                    () => {
                        frm.call("request_provision_site", { signup_name: frm.doc.name })
                            .then(() => {
                                frappe.show_alert("Site provisioning queued.");
                                frm.reload_doc();
                            });
                    }
                );
            }, "Provisioning");
        }

        if (frm.doc.provisioning_status === "Failed") {
            frm.add_custom_button("Retry Provisioning", () => {
                frm.call("retry_provisioning", { signup_name: frm.doc.name })
                    .then(() => {
                        frappe.show_alert("Provisioning retry queued.");
                        frm.reload_doc();
                    });
            }, "Provisioning");
        }

        if (frm.doc.provisioning_status === "Completed" && frm.doc.site_name) {
            frm.add_custom_button("Suspend Site", () => {
                frappe.confirm(
                    "Suspend tenant access for this client site? This will preserve data but block active users.",
                    () => {
                        frm.call("suspend_site", { signup_name: frm.doc.name })
                            .then(() => {
                                frappe.show_alert("Tenant site suspended.");
                                frm.reload_doc();
                            });
                    }
                );
            }, "Provisioning");
        }

        if (frm.doc.provisioning_status === "Suspended") {
            frm.add_custom_button("Reactivate Site", () => {
                frappe.confirm(
                    "Reactivate the suspended tenant site?",
                    () => {
                        frm.call("reactivate_site", { signup_name: frm.doc.name })
                            .then(() => {
                                frappe.show_alert("Tenant site reactivated.");
                                frm.reload_doc();
                            });
                    }
                );
            }, "Provisioning");
        }
    },
});
