/*
 * Builds the wallet overview and controls the gallery in wallet.html using
 * data supplied by the wallet controller. For example, tapping a ticket card
 * loads its protected image URL into the large photo viewer.
 */
(() => {
  const wallet = document.getElementById("wallet-preview");
  const previewNote = document.getElementById("wallet-preview-note");
  const itemsList = document.getElementById("wallet-items-list");
  const emptyState = document.getElementById("wallet-empty-state");
  const linkList = document.getElementById("wallet-links");
  const gallery = document.getElementById("wallet-image-gallery");
  const galleryTitle = document.getElementById("wallet-image-gallery-title");
  const galleryPhoto = document.getElementById("wallet-image-gallery-photo");
  const galleryCount = document.getElementById("wallet-image-gallery-count");
  const galleryClose = document.getElementById("wallet-image-gallery-close");
  const galleryPrevious = document.getElementById("wallet-image-gallery-previous");
  const galleryNext = document.getElementById("wallet-image-gallery-next");

  if (
    !wallet ||
    !previewNote ||
    !itemsList ||
    !emptyState ||
    !linkList ||
    !gallery ||
    !galleryTitle ||
    !galleryPhoto ||
    !galleryCount ||
    !galleryClose ||
    !galleryPrevious ||
    !galleryNext
  ) {
    return;
  }

  const savedPreview = JSON.parse(document.getElementById("wallet-data").textContent);

  const currency = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  });
  const entries = [
    ...(Array.isArray(savedPreview.tickets) ? savedPreview.tickets : []),
    ...(Array.isArray(savedPreview.stays) ? savedPreview.stays : []),
  ];
  const links = Array.isArray(savedPreview.links) ? savedPreview.links : [];
  const galleryPhotos = [];

  const makeItemCard = (entry, type) => {
    const titleText =
      typeof entry.title === "string" && entry.title.trim()
        ? entry.title
        : type === "ticket"
          ? "Flight ticket"
          : "Accommodation";
    const hasImage = typeof entry.image === "string" && entry.image.length > 0;
    const card = document.createElement(hasImage ? "button" : "article");
    card.className = `wallet-item-card wallet-item-${type}`;
    if (hasImage) {
      card.type = "button";
      card.classList.add("wallet-item-card-gallery");
      card.setAttribute("aria-label", `Open photo gallery for ${titleText}`);
      card.dataset.galleryIndex = String(galleryPhotos.length);
      galleryPhotos.push({ title: titleText, source: entry.image });
    }

    const header = document.createElement("div");
    header.className = "wallet-item-card-topline";
    const title = document.createElement("strong");
    title.textContent = titleText;
    const kind = document.createElement("span");
    kind.className = "wallet-item-kind";
    kind.textContent = type === "ticket" ? "Ticket" : "Hotel";
    header.append(title, kind);
    card.appendChild(header);

    if (Number.isFinite(entry.price)) {
      const note = document.createElement("p");
      note.className = "wallet-item-budget-note";
      note.textContent = "Counted as an expense in the total budget";
      card.appendChild(note);
    }
    if (hasImage) {
      const photoHint = document.createElement("span");
      photoHint.className = "wallet-item-photo-hint";
      const icon = document.createElement("i");
      icon.className = "bi bi-image";
      icon.setAttribute("aria-hidden", "true");
      photoHint.append(icon, document.createTextNode("Tap"));
      card.appendChild(photoHint);
    }
    return card;
  };

  const itemCards = entries
    .filter((entry) => entry && typeof entry === "object")
    .map((entry) => makeItemCard(entry, entry.type === "stay" ? "stay" : "ticket"));
  itemsList.replaceChildren(...(itemCards.length ? itemCards : [emptyState]));

  const linkElements = links
    .filter((link) => link && typeof link.name === "string" && typeof link.url === "string")
    .map((link) => {
      let url;
      try {
        url = new URL(link.url);
      } catch {
        return null;
      }
      if (url.protocol !== "http:" && url.protocol !== "https:") {
        return null;
      }

      const anchor = document.createElement("a");
      anchor.className = "wallet-link-chip";
      anchor.href = url.href;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      anchor.title = url.href;
      anchor.textContent = link.name;
      return anchor;
    })
    .filter(Boolean);
  linkList.replaceChildren(...linkElements);

  let activeGalleryIndex = 0;
  const showGalleryPhoto = (index) => {
    activeGalleryIndex = (index + galleryPhotos.length) % galleryPhotos.length;
    const photo = galleryPhotos[activeGalleryIndex];
    galleryTitle.textContent = photo.title;
    galleryPhoto.src = photo.source;
    galleryPhoto.alt = `Uploaded photo for ${photo.title}`;
    galleryCount.textContent = `${activeGalleryIndex + 1} of ${galleryPhotos.length}`;
    galleryPrevious.hidden = galleryPhotos.length < 2;
    galleryNext.hidden = galleryPhotos.length < 2;
  };

  itemsList.addEventListener("click", (event) => {
    const card = event.target.closest("[data-gallery-index]");
    if (!card || !galleryPhotos.length) {
      return;
    }
    showGalleryPhoto(Number(card.dataset.galleryIndex));
    gallery.showModal();
  });
  galleryClose.addEventListener("click", () => gallery.close());
  galleryPrevious.addEventListener("click", () => {
    showGalleryPhoto(activeGalleryIndex - 1);
  });
  galleryNext.addEventListener("click", () => {
    showGalleryPhoto(activeGalleryIndex + 1);
  });
  gallery.addEventListener("click", (event) => {
    if (event.target === gallery) {
      gallery.close();
    }
  });
  gallery.addEventListener("close", () => {
    galleryPhoto.removeAttribute("src");
    galleryPhoto.alt = "";
  });

  const budget =
    typeof savedPreview.budget === "number" && Number.isFinite(savedPreview.budget)
      ? savedPreview.budget
      : null;
  const spentCents = entries.reduce(
    (total, entry) =>
      entry &&
      typeof entry === "object" &&
      typeof entry.price === "number" &&
      Number.isFinite(entry.price)
        ? total + Math.round(entry.price * 100)
        : total,
    0,
  );
  const spent = spentCents / 100;
  const percentage =
    budget === null
      ? null
      : budget > 0
        ? Math.round((spent / budget) * 100)
        : spent > 0
          ? 100
          : 0;
  const budgetAmount = document.getElementById("wallet-budget-amount");
  const spentSummary = document.getElementById("wallet-spent-summary");
  const spentPercentage = document.getElementById("wallet-spent-percentage");
  const progress = document.getElementById("wallet-budget-progress");
  const progressBar = document.getElementById("wallet-budget-progress-bar");

  budgetAmount.textContent = budget === null ? "Not set" : currency.format(budget);
  spentSummary.textContent = `${currency.format(spent)} tracked expenses`;
  spentPercentage.textContent = percentage === null ? "—" : `${percentage}%`;
  progress.setAttribute("aria-valuenow", String(Math.min(100, percentage || 0)));
  progressBar.style.width = `${Math.min(100, percentage || 0)}%`;
})();
