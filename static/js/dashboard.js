/* Dashboard interaction polish: button feedback for long-running actions. */
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".page-content form button[type=submit]").forEach(function (button) {
    button.addEventListener("click", function () {
      var label = button.textContent;
      button.disabled = true;
      button.textContent = "Working…";
      window.setTimeout(function () {
        button.disabled = false;
        button.textContent = label;
      }, 8000);
    });
  });
});
