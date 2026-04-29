frappe.ui.form.on("HR Document", {
  refresh: function (frm) {
    const isHr = frappe.user.has_role(["HR Manager", "HR User"]);
    const isPayroll = frappe.user.has_role(["Payroll Manager", "Payroll User"]);
    const isManager = frappe.user.has_role("Manager");
    const isEmployee = frappe.user.has_role("Employee");

    if ((isHr || isPayroll) && frm.doc.docstatus === 0 && frm.doc.status !== "Archived") {
      frm.add_custom_button("Upload New Version", () => {
        const dialog = new frappe.ui.Dialog({
          title: "Upload New Document Version",
          fields: [
            {
              fieldtype: "Attach",
              fieldname: "new_file",
              label: "New File",
              reqd: 1,
            },
            {
              fieldtype: "Small Text",
              fieldname: "change_notes",
              label: "Change Notes",
            },
          ],
        });

        dialog.set_primary_action("Upload", () => {
          const values = dialog.get_values();
          if (!values) {
            return;
          }
          frappe.call({
            method: "rbp_hrms_portal.api.document_repository.upload_new_version",
            args: {
              hr_document: frm.doc.name,
              file: values.new_file,
              change_notes: values.change_notes,
            },
            callback: function (response) {
              if (!response.exc) {
                frappe.show_alert({ message: "New version uploaded.", indicator: "green" });
                frm.reload_doc();
                dialog.hide();
              }
            },
          });
        });

        dialog.show();
      });
    }

    if (frappe.user.has_role("HR Manager") && frm.doc.docstatus === 0 && frm.doc.status !== "Archived") {
      frm.add_custom_button("Archive Document", () => {
        frm.set_value("status", "Archived");
        frm.save();
      });
    }

    if (frm.doc.requires_acknowledgement && isEmployee) {
      frm.add_custom_button("Acknowledge Document", () => {
        frappe.call({
          method: "rbp_hrms_portal.api.document_repository.acknowledge_document",
          args: { hr_document: frm.doc.name },
          callback: function (response) {
            if (!response.exc) {
              frappe.show_alert({ message: "Document acknowledged.", indicator: "green" });
              frm.reload_doc();
            }
          },
        });
      });
    }
  },
});
