/* Drag-and-drop upload feedback. Server-side validation remains authoritative. */
document.addEventListener("DOMContentLoaded", function () {
  var dropzone = document.getElementById("dropzone");
  var input = document.getElementById("id_file");
  var panel = document.getElementById("selectedFile");
  var nameEl = document.getElementById("selectedName");
  var metaEl = document.getElementById("selectedMeta");
  var statusEl = document.getElementById("selectedStatus");
  var submit = document.getElementById("uploadSubmit");
  var form = document.getElementById("uploadForm");
  if (!dropzone || !input || !panel) return;

  function formatSize(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function showFile(file) {
    if (!file) return;
    nameEl.textContent = file.name;
    var ext = file.name.split(".").pop().toLowerCase();
    metaEl.textContent = formatSize(file.size) + " · " + ext.toUpperCase() + " file";
    panel.classList.add("visible");
    var maxMb = form ? parseFloat(form.getAttribute("data-max-mb")) : 10;
    var valid = ["csv", "xlsx"].indexOf(ext) !== -1 && file.size > 0 && file.size <= maxMb * 1024 * 1024;
    statusEl.textContent = valid ? "Ready" : "Check file";
    statusEl.className = "badge " + (valid ? "badge-success" : "badge-danger");
    if (submit) submit.disabled = !valid;
  }

  input.addEventListener("change", function () { showFile(input.files[0]); });
  ["dragenter", "dragover"].forEach(function (eventName) {
    dropzone.addEventListener(eventName, function (event) {
      event.preventDefault();
      dropzone.classList.add("drag-over");
    });
  });
  ["dragleave", "drop"].forEach(function (eventName) {
    dropzone.addEventListener(eventName, function (event) {
      event.preventDefault();
      dropzone.classList.remove("drag-over");
    });
  });
  dropzone.addEventListener("drop", function (event) {
    var file = event.dataTransfer && event.dataTransfer.files[0];
    if (!file) return;
    input.files = event.dataTransfer.files;
    showFile(file);
  });
  if (form) {
    form.addEventListener("submit", function () {
      if (submit) { submit.disabled = true; submit.textContent = "Analysing…"; }
    });
  }
});
