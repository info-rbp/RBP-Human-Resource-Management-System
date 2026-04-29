document.addEventListener("DOMContentLoaded", function () {
  const status = document.getElementById("documents-status");
  const loading = document.getElementById("documents-loading");
  const container = document.getElementById("documents-list");

  async function fetchDocuments() {
    try {
      const response = await fetch("/api/method/rbp_hrms_portal.api.document_repository.get_my_documents", {
        credentials: "same-origin",
      });
      const payload = await response.json();
      if (!response.ok || payload.exc) {
        throw new Error(payload.message || "Unable to load HR documents.");
      }
      renderDocuments(payload.message.documents || []);
    } catch (error) {
      loading.style.display = "none";
      status.textContent = error.message || "Unable to load HR documents.";
      status.className = "status-message error";
    }
  }

  function renderDocuments(documents) {
    loading.style.display = "none";
    if (!documents.length) {
      container.innerHTML = "<p>No documents are currently assigned to you.</p>";
      return;
    }

    const table = document.createElement("table");
    table.className = "document-table";

    const header = document.createElement("thead");
    header.innerHTML = `
      <tr>
        <th>Title</th>
        <th>Type</th>
        <th>Category</th>
        <th>Status</th>
        <th>Expiry</th>
        <th>Confidentiality</th>
        <th>Acknowledgement</th>
        <th>Action</th>
      </tr>
    `;
    table.appendChild(header);

    const body = document.createElement("tbody");
    documents.forEach((doc) => {
      const row = document.createElement("tr");
      row.innerHTML = `
        <td>${doc.document_title || doc.name}</td>
        <td>${doc.document_type || "—"}</td>
        <td>${doc.document_category || "—"}</td>
        <td>${doc.status || "—"}</td>
        <td>${doc.expiry_date || "—"}</td>
        <td>${doc.confidentiality_level || "—"}</td>
        <td>${renderAcknowledgement(doc.acknowledgement)}</td>
        <td class="action-cell">${renderActions(doc)}</td>
      `;
      body.appendChild(row);
    });
    table.appendChild(body);
    container.innerHTML = "";
    container.appendChild(table);
  }

  function renderAcknowledgement(ack) {
    if (!ack) {
      return "Not required";
    }
    const status = ack.status || "Pending";
    return `${status}${ack.acknowledged_on ? ` on ${ack.acknowledged_on}` : ""}`;
  }

  function renderActions(doc) {
    let actions = [];
    if (doc.file_url) {
      actions.push(`<a href="${doc.file_url}" class="button-small" target="_blank" rel="noopener">Download</a>`);
    }
    if (doc.requires_acknowledgement && doc.acknowledgement && doc.acknowledgement.status !== "Acknowledged") {
      actions.push(`<button class="button-small acknowledge-button" data-doc="${doc.name}">Acknowledge</button>`);
    }
    return actions.join(" ") || "—";
  }

  container.addEventListener("click", function (event) {
    if (!event.target.classList.contains("acknowledge-button")) {
      return;
    }
    const name = event.target.dataset.doc;
    if (!name) {
      return;
    }
    acknowledgeDocument(name, event.target);
  });

  async function acknowledgeDocument(name, button) {
    button.disabled = true;
    try {
      const response = await fetch("/api/method/rbp_hrms_portal.api.document_repository.acknowledge_document", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        },
        body: `hr_document=${encodeURIComponent(name)}`,
      });
      const payload = await response.json();
      if (!response.ok || payload.exc) {
        throw new Error(payload.message || "Unable to acknowledge document.");
      }
      status.textContent = "Document acknowledged successfully.";
      status.className = "status-message success";
      fetchDocuments();
    } catch (error) {
      status.textContent = error.message;
      status.className = "status-message error";
    } finally {
      button.disabled = false;
    }
  }

  fetchDocuments();
});
