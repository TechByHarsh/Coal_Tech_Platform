/* Chat conveniences: suggested questions, scrolling, submit feedback */
document.addEventListener("DOMContentLoaded", function () {
  var textarea = document.getElementById("id_message");
  var form = document.getElementById("chatForm");
  var messages = document.getElementById("chatMessages");
  if (messages) messages.scrollTop = messages.scrollHeight;

  document.querySelectorAll("#suggestedQuestions button").forEach(function (button) {
    button.addEventListener("click", function () {
      if (!textarea) return;
      textarea.value = button.textContent.trim();
      textarea.focus();
    });
  });

  if (textarea) {
    textarea.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        if (form) form.submit();
      }
    });
  }
  if (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector("button[type=submit]");
      if (button) { button.disabled = true; button.textContent = "Thinking…"; }
    });
  }
});
