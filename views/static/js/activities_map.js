(() => {
  if (!window.L) {
    return;
  }

  const defaultCenter = [37.7749, -122.4194];

  document.querySelectorAll("[data-leaflet-map]").forEach((element) => {
    let locations = [];
    try {
      locations = JSON.parse(element.dataset.mapLocations || "[]");
    } catch (error) {
      console.error("Could not read the trip's map locations.", error);
    }

    const map = L.map(element, {
      scrollWheelZoom: false,
    });
    const firstLocation = locations.find((location) =>
      Number.isFinite(Number(location.latitude)) &&
      Number.isFinite(Number(location.longitude))
    );
    const center = firstLocation
      ? [Number(firstLocation.latitude), Number(firstLocation.longitude)]
      : defaultCenter;

    map.setView(center, firstLocation ? 13 : 11);

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);

    const markers = [];
    let selectedMarker = null;
    const status = document.getElementById(`${element.id}-status`);
    const locationInput = document.getElementById("activity-location");

    locations.forEach((location) => {
      const latitude = Number(location.latitude);
      const longitude = Number(location.longitude);
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
        return;
      }

      const label = location.name || location.location || "Trip location";
      const marker = L.marker([latitude, longitude]).addTo(map).bindPopup(label);
      marker.tripLocation = location;
      markers.push(marker);
      marker.on("click", () => {
        if (element.dataset.mapMode === "pick" && locationInput) {
          locationInput.value = location.location || label;
        }
      });
    });

    if (element.dataset.mapMode === "pick") {
      map.on("click", (event) => {
        const { lat, lng } = event.latlng;
        if (selectedMarker) {
          selectedMarker.setLatLng(event.latlng);
        } else {
          selectedMarker = L.marker(event.latlng).addTo(map);
        }

        if (locationInput && !locationInput.value.trim()) {
          locationInput.value = `Map pin (${lat.toFixed(5)}, ${lng.toFixed(5)})`;
        }

        if (status) {
          status.textContent = `Location point selected: ${lat.toFixed(5)}, ${lng.toFixed(5)}.`;
        }
      });
    }

    document.querySelectorAll(`[data-map-search="${element.id}"]`).forEach((button) => {
      button.addEventListener("click", () => {
        const inputId = element.id === "activities-map"
          ? "activities-map-search"
          : "activity-location";
        const input = document.getElementById(inputId);
        const query = input ? input.value.trim().toLowerCase() : "";
        if (!query) {
          if (status) {
            status.textContent = "Enter a trip location to search.";
          }
          return;
        }

        const match = markers.find((marker) => {
          const point = marker.tripLocation;
          const label = `${point.name || ""} ${point.location || ""}`.toLowerCase();
          return label.includes(query);
        });

        if (match) {
          map.setView(match.getLatLng(), 15);
          match.openPopup();
          if (element.dataset.mapMode === "pick" && locationInput) {
            locationInput.value = match.tripLocation.location || match.tripLocation.name || "";
          }
          if (status) {
            status.textContent = `Showing ${match.tripLocation.name || match.tripLocation.location}.`;
          }
        } else if (status) {
          status.textContent = "No matching saved trip location. You can still select a point on the map.";
        }
      });
    });

    window.setTimeout(() => map.invalidateSize(), 0);
  });
})();
