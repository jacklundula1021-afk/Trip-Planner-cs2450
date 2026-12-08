/*
 * Shows the permission message supplied by activities.html when a participant
 * presses the unavailable Add Activity control. The activity controller also
 * checks permissions on the server; for example, only an organizer can add.
 */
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
