(() => {
  const participantCheckboxes = document.querySelectorAll(".participant-checkbox");
  const selectedParticipants = document.getElementById("selected-participants");
  const participantToggleLabel = document.getElementById("participant-toggle-label");

  const renderSelectedParticipants = () => {
    if (!selectedParticipants || !participantToggleLabel) {
      return;
    }

    const selected = Array.from(participantCheckboxes).filter((checkbox) => checkbox.checked);
    participantToggleLabel.textContent = selected.length
      ? `${selected.length} participant${selected.length === 1 ? "" : "s"} selected`
      : "Choose trip members";
    selectedParticipants.replaceChildren();

    if (!selected.length) {
      const hint = document.createElement("span");
      hint.className = "selection-hint";
      hint.textContent = "Selected participants will appear here.";
      selectedParticipants.appendChild(hint);
      return;
    }

    selected.forEach((checkbox) => {
      const chip = document.createElement("span");
      chip.className = "participant-chip";
      const icon = document.createElement("i");
      icon.className = "bi bi-person-fill";
      icon.setAttribute("aria-hidden", "true");
      chip.append(icon, document.createTextNode(checkbox.dataset.memberName || "Trip member"));
      selectedParticipants.appendChild(chip);
    });
  };

  participantCheckboxes.forEach((checkbox) => {
    checkbox.addEventListener("change", renderSelectedParticipants);
  });
  renderSelectedParticipants();

  const form = document.querySelector(".trip-form[data-ui-only='true']");
  if (form) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const status = document.getElementById("form-submit-status");
      if (status) {
        status.textContent = "Preview only — the activity and participant selections have not been saved.";
      }
    });
  }
})();
