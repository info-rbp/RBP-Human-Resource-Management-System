document.addEventListener("DOMContentLoaded", function () {
  const form = document.querySelector("#rbp-hrms-signup-form");
  const statusBlock = document.querySelector("#signup-status");
  const submitButton = form && form.querySelector("button[type=submit]");

  if (!form) {
    return;
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (statusBlock) {
      statusBlock.textContent = "Thank you! Signup placeholder received. Stripe checkout will be added in Phase 2.";
    }
    if (submitButton) {
      submitButton.textContent = "Coming soon";
      submitButton.disabled = true;
    }
  });
});
