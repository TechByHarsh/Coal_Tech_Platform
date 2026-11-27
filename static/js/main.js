/* Global UI behaviour: icons, navigation, dropdowns, confirmations, toasts */
document.addEventListener("DOMContentLoaded", function () {
  if (window.lucide) window.lucide.createIcons();

  var sidebarToggle = document.getElementById("sidebarToggle");
  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", function () {
      document.body.classList.toggle("sidebar-collapsed");
      window.setTimeout(function () { if (window.lucide) window.lucide.createIcons(); }, 200);
    });
  }

  var mobileToggle = document.getElementById("mobileNavToggle");
  var scrim = document.getElementById("sidebarScrim");
  function closeMobile() { document.body.classList.remove("sidebar-open"); }
  if (mobileToggle) {
    mobileToggle.addEventListener("click", function () {
      document.body.classList.toggle("sidebar-open");
    });
  }
  if (scrim) scrim.addEventListener("click", closeMobile);

  var publicToggle = document.getElementById("publicNavToggle");
  var publicNav = document.getElementById("publicNav");
  if (publicToggle && publicNav) {
    publicToggle.addEventListener("click", function () { publicNav.classList.toggle("open"); });
  }

  var userTrigger = document.getElementById("userTrigger");
  var userDropdown = document.getElementById("userDropdown");
  if (userTrigger && userDropdown) {
    userTrigger.addEventListener("click", function (event) {
      event.stopPropagation();
      var open = userDropdown.classList.toggle("open");
      userTrigger.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.addEventListener("click", function (event) {
      if (!userDropdown.contains(event.target)) {
        userDropdown.classList.remove("open");
        userTrigger.setAttribute("aria-expanded", "false");
      }
    });
  }

  var modal = document.getElementById("confirmModal");
  var pendingForm = null;
  document.querySelectorAll("[data-confirm-target]").forEach(function (button) {
    button.addEventListener("click", function () {
      pendingForm = document.getElementById(button.getAttribute("data-confirm-target"));
      if (modal) modal.classList.remove("hidden");
    });
  });
  var cancel = document.getElementById("confirmCancel");
  if (cancel) cancel.addEventListener("click", function () { pendingForm = null; modal.classList.add("hidden"); });
  var accept = document.getElementById("confirmAccept");
  if (accept) accept.addEventListener("click", function () {
    if (pendingForm) pendingForm.submit();
  });
  if (modal) {
    modal.addEventListener("click", function (event) {
      if (event.target === modal) { pendingForm = null; modal.classList.add("hidden"); }
    });
  }

  document.querySelectorAll(".messages-stack .alert").forEach(function (toast) {
    window.setTimeout(function () {
      toast.classList.add("hiding");
      window.setTimeout(function () { toast.remove(); }, 250);
    }, 5000);
  });
});
