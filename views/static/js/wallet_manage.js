/*
 * Makes the wallet_manage.html form interactive and submits its data and
 * photos to the wallet controller. For example, it previews a selected
 * ticket photo and sends the file when the member saves the wallet.
 */
(() => {
  const form = document.getElementById("wallet-manage-form");
  const saveButton = document.getElementById("wallet-save-submit");
  const formError = document.getElementById("wallet-form-error");
  const formStatus = document.getElementById("wallet-form-status");
  if (!form || !saveButton || !formError || !formStatus) {
    return;
  }

  const savedWallet = JSON.parse(document.getElementById("wallet-data").textContent);
  const entryLists = new Map(
    Array.from(form.querySelectorAll("[data-entry-list]")).map((list) => [
      list.dataset.entryList,
      list,
    ]),
  );
  form.elements.namedItem("budget_limit").value = savedWallet.budget ?? "";

  const addEntry = (type, entry = null) => {
    const list = entryLists.get(type);
    const template = document.querySelector(`[data-wallet-entry-template="${type}"]`);
    list.appendChild(template.content.cloneNode(true));
    const row = list.lastElementChild;
    if (!entry) {
      return row;
    }
    if (type === "link") {
      row.querySelector('[data-field="name"]').value = entry.name;
      row.querySelector('[data-field="url"]').value = entry.url;
    } else {
      row.querySelector('[data-field="title"]').value = entry.title;
      row.querySelector('[data-field="price"]').value = entry.price ?? "";
      if (entry.image) {
        row.dataset.imageId = String(entry.id);
        const preview = row.querySelector('[data-field="image-preview"]');
        preview.src = entry.image;
        preview.hidden = false;
        row.querySelector("[data-wallet-remove-image]").hidden = false;
      }
    }
    return row;
  };

  const releaseImagePreview = (imageInput) => {
    if (imageInput.dataset.previewUrl) {
      URL.revokeObjectURL(imageInput.dataset.previewUrl);
      delete imageInput.dataset.previewUrl;
    }
  };

  form.querySelectorAll("[data-wallet-add]").forEach((button) => {
    button.addEventListener("click", () => {
      addEntry(button.dataset.walletAdd).querySelector("input").focus();
    });
  });

  form.addEventListener("change", (event) => {
    if (!event.target.matches('[data-field="image"]')) {
      return;
    }
    const input = event.target;
    const row = input.closest("[data-wallet-entry]");
    const preview = row.querySelector('[data-field="image-preview"]');
    releaseImagePreview(input);
    if (input.files[0]) {
      input.dataset.previewUrl = URL.createObjectURL(input.files[0]);
      preview.src = input.dataset.previewUrl;
      preview.hidden = false;
      row.querySelector("[data-wallet-remove-image]").hidden = false;
    } else if (row.dataset.imageId) {
      preview.src = row.dataset.savedImage;
      preview.hidden = false;
    } else {
      preview.removeAttribute("src");
      preview.hidden = true;
      row.querySelector("[data-wallet-remove-image]").hidden = true;
    }
  });

  form.addEventListener("click", (event) => {
    const removeImage = event.target.closest("[data-wallet-remove-image]");
    if (removeImage) {
      const row = removeImage.closest("[data-wallet-entry]");
      const imageInput = row.querySelector('[data-field="image"]');
      releaseImagePreview(imageInput);
      imageInput.value = "";
      delete row.dataset.imageId;
      delete row.dataset.savedImage;
      const preview = row.querySelector('[data-field="image-preview"]');
      preview.removeAttribute("src");
      preview.hidden = true;
      removeImage.hidden = true;
      return;
    }
    const removeButton = event.target.closest("[data-wallet-remove]");
    if (removeButton) {
      const row = removeButton.closest("[data-wallet-entry]");
      const imageInput = row.querySelector('[data-field="image"]');
      if (imageInput) {
        releaseImagePreview(imageInput);
      }
      row.remove();
    }
  });

  const validateEntries = () => {
    form.querySelectorAll('[data-wallet-entry="link"]').forEach((row) => {
      const nameInput = row.querySelector('[data-field="name"]');
      const urlInput = row.querySelector('[data-field="url"]');
      const name = nameInput.value.trim();
      const href = urlInput.value.trim();
      nameInput.setCustomValidity("");
      urlInput.setCustomValidity("");
      if (!name && !href) {
        return;
      }
      if (!name || !href) {
        (name ? urlInput : nameInput).setCustomValidity("Add both a link name and URL.");
        return;
      }
      try {
        const url = new URL(href);
        if (url.protocol !== "http:" && url.protocol !== "https:") {
          urlInput.setCustomValidity("Use a link that starts with http:// or https://.");
        }
      } catch {
        urlInput.setCustomValidity("Enter a valid http:// or https:// link.");
      }
    });

    form.querySelectorAll('[data-wallet-entry="ticket"], [data-wallet-entry="stay"]').forEach((row) => {
      const titleInput = row.querySelector('[data-field="title"]');
      const imageInput = row.querySelector('[data-field="image"]');
      const priceInput = row.querySelector('[data-field="price"]');
      const hasDetails =
        titleInput.value.trim() || imageInput.files.length > 0 ||
        row.dataset.imageId || priceInput.value !== "";
      titleInput.setCustomValidity(hasDetails && !titleInput.value.trim() ? "Add a name or location." : "");
      const file = imageInput.files[0];
      imageInput.setCustomValidity(
        file && file.size > 5 * 1024 * 1024
          ? "Each photo must be no larger than 5 MB."
          : file && !["image/png", "image/jpeg", "image/gif", "image/webp"].includes(file.type)
            ? "Choose a PNG, JPEG, GIF, or WebP image."
            : "",
      );
    });
    return form.checkValidity();
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    formError.hidden = true;
    if (!validateEntries()) {
      form.reportValidity();
      return;
    }

    const payload = new FormData();
    const items = [];
    form.querySelectorAll('[data-wallet-entry="ticket"], [data-wallet-entry="stay"]').forEach((row) => {
      const title = row.querySelector('[data-field="title"]').value.trim();
      const price = row.querySelector('[data-field="price"]').value;
      const file = row.querySelector('[data-field="image"]').files[0];
      if (!title && !price && !file && !row.dataset.imageId) {
        return;
      }
      if (file) {
        payload.append(`image_${items.length}`, file);
      }
      items.push({
        kind: row.dataset.walletEntry,
        title,
        price,
        image_id: row.dataset.imageId ? Number(row.dataset.imageId) : null,
      });
    });
    const links = Array.from(form.querySelectorAll('[data-wallet-entry="link"]'))
      .map((row) => ({
        name: row.querySelector('[data-field="name"]').value.trim(),
        url: row.querySelector('[data-field="url"]').value.trim(),
      }))
      .filter((link) => link.name || link.url);
    payload.append("wallet", JSON.stringify({
      budget: form.elements.namedItem("budget_limit").value,
      items,
      links,
    }));

    saveButton.disabled = true;
    formStatus.textContent = "Saving your wallet…";
    try {
      const response = await fetch(form.action, { method: "POST", body: payload });
      if (response.redirected) {
        throw new Error("Your session has expired. Sign in again before saving your wallet.");
      }
      if (!response.ok) {
        const data = response.headers.get("content-type")?.includes("application/json")
          ? await response.json()
          : null;
        throw new Error(data?.error || `Could not save your wallet (HTTP ${response.status}).`);
      }
      window.location.assign(form.dataset.walletUrl);
    } catch (error) {
      formError.textContent = error instanceof Error ? error.message : "Could not save your wallet.";
      formError.hidden = false;
      formStatus.textContent = "";
      saveButton.disabled = false;
    }
  });

  for (const [type, entries] of [
    ["ticket", savedWallet.tickets],
    ["stay", savedWallet.stays],
    ["link", savedWallet.links],
  ]) {
    if (!entries.length) {
      addEntry(type);
    } else {
      entries.forEach((entry) => {
        const row = addEntry(type, entry);
        if (entry.image) {
          row.dataset.savedImage = entry.image;
        }
      });
    }
  }
})();
