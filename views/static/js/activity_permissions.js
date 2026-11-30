(() => {
  const button = document.querySelector(".add-activity-button-denied");
  const message = document.getElementById("activity-permission-message");

  if (!button || !message) {
    return;
  }

  button.addEventListener("click", () => {
    message.textContent = button.dataset.permissionMessage;
    message.hidden = false;
  });
})();
