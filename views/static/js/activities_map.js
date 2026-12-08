/*
 * Connects the activity maps in activities.html and form_template.html to
 * Leaflet and the activity controller's location endpoints. For example, a
 * user can search for a museum or click a map point to select its coordinates.
 */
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

    const map = L.map(element, { scrollWheelZoom: false });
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
    const status = document.getElementById(`${element.id}-status`);
    const locationInput = document.getElementById("activity-location");
    const latitudeInput = document.getElementById("activity-location-latitude");
    const longitudeInput = document.getElementById("activity-location-longitude");
    const resultsContainer = document.getElementById(`${element.id}-search-results`);
    const searchInput = document.getElementById(
      element.id === "activities-map" ? "activities-map-search" : "activity-location"
    );
    let selectedMarker = null;
    let searchMarker = null;
    let requestSequence = 0;

    const setStatus = (message) => {
      if (status) {
        status.textContent = message;
      }
    };

    const popupContent = (place) => {
      const content = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = place.name || "Selected place";
      content.appendChild(title);
      if (place.displayName || place.location) {
        const detail = document.createElement("div");
        detail.textContent = place.displayName || place.location;
        content.appendChild(detail);
      }
      return content;
    };

    const clearResults = () => {
      if (resultsContainer) {
        resultsContainer.replaceChildren();
        resultsContainer.hidden = true;
      }
    };

    const selectPlace = (place, existingMarker = null) => {
      requestSequence += 1;
      const latitude = Number(place.latitude);
      const longitude = Number(place.longitude);
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
        setStatus("The selected place does not have valid map coordinates.");
        return;
      }

      clearResults();
      map.flyTo([latitude, longitude], 15);

      if (element.dataset.mapMode === "pick") {
        if (selectedMarker && selectedMarker !== existingMarker) {
          map.removeLayer(selectedMarker);
        }
        selectedMarker = existingMarker || L.marker([latitude, longitude]).addTo(map);
        selectedMarker.setLatLng([latitude, longitude]);
        selectedMarker.bindPopup(popupContent(place)).openPopup();

        if (locationInput) {
          locationInput.value = place.displayName || place.location || place.name || "";
        }
        if (latitudeInput) {
          latitudeInput.value = latitude.toFixed(6);
        }
        if (longitudeInput) {
          longitudeInput.value = longitude.toFixed(6);
        }
      } else {
        if (searchMarker) {
          map.removeLayer(searchMarker);
        }
        searchMarker = L.marker([latitude, longitude]).addTo(map);
        searchMarker.bindPopup(popupContent(place)).openPopup();
      }

      setStatus(`Showing ${place.name || place.displayName || "selected place"} on the map.`);
    };

    locations.forEach((location) => {
      const latitude = Number(location.latitude);
      const longitude = Number(location.longitude);
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
        return;
      }

      const marker = L.marker([latitude, longitude]).addTo(map);
      marker.tripLocation = location;
      marker.bindPopup(popupContent(location));
      markers.push(marker);
      marker.on("click", () => {
        if (element.dataset.mapMode === "pick") {
          selectPlace(
            {
              name: location.name || "Activity location",
              location: location.location || "",
              displayName: location.location || location.name || "",
              latitude,
              longitude,
            },
            marker
          );
        }
      });
    });

    if (markers.length > 1) {
      map.fitBounds(L.featureGroup(markers).getBounds().pad(0.15));
    }

    if (element.dataset.mapMode === "pick") {
      const initialLatitude = Number(latitudeInput && latitudeInput.value);
      const initialLongitude = Number(longitudeInput && longitudeInput.value);
      if (Number.isFinite(initialLatitude) && Number.isFinite(initialLongitude)) {
        selectedMarker = L.marker([initialLatitude, initialLongitude]).addTo(map);
        selectedMarker.bindPopup(
          popupContent({
            name: locationInput && locationInput.value,
            displayName: locationInput && locationInput.value,
          })
        );
        map.setView([initialLatitude, initialLongitude], 15);
      }

      map.on("click", async (event) => {
        const sequence = ++requestSequence;
        const { lat, lng } = event.latlng;
        clearResults();
        if (locationInput) {
          locationInput.value = "";
        }
        if (latitudeInput) {
          latitudeInput.value = "";
        }
        if (longitudeInput) {
          longitudeInput.value = "";
        }
        if (selectedMarker) {
          map.removeLayer(selectedMarker);
        }
        selectedMarker = L.marker(event.latlng).addTo(map);
        setStatus("Looking up the selected map location…");

        if (!element.dataset.locationReverseUrl) {
          setStatus("Location lookup is unavailable for this preview.");
          return;
        }

        const query = new URLSearchParams({ lat: String(lat), lon: String(lng) });
        try {
          const response = await fetch(
            `${element.dataset.locationReverseUrl}?${query.toString()}`,
            { headers: { Accept: "application/json" } }
          );
          const payload = await response.json();
          if (sequence !== requestSequence) {
            return;
          }
          if (!response.ok) {
            throw new Error(payload.error || "Could not identify that map location.");
          }
          selectedMarker.bindPopup(popupContent(payload.result)).openPopup();
          selectPlace(payload.result, selectedMarker);
        } catch (error) {
          if (sequence !== requestSequence) {
            return;
          }
          map.removeLayer(selectedMarker);
          selectedMarker = null;
          setStatus(error.message || "Could not identify that map location.");
        }
      });

      if (locationInput) {
        locationInput.addEventListener("input", () => {
          requestSequence += 1;
          clearResults();
          if (latitudeInput) {
            latitudeInput.value = "";
          }
          if (longitudeInput) {
            longitudeInput.value = "";
          }
          if (selectedMarker) {
            map.removeLayer(selectedMarker);
            selectedMarker = null;
          }
        });
      }
    }

    if (searchInput && element.dataset.mapMode !== "pick") {
      searchInput.addEventListener("input", () => {
        requestSequence += 1;
        clearResults();
      });
    }

    const searchPlaces = async () => {
      const query = searchInput ? searchInput.value.trim() : "";
      if (!query) {
        setStatus("Enter a place name to search.");
        return;
      }
      if (!element.dataset.locationSearchUrl) {
        setStatus("Location search is unavailable for this preview.");
        return;
      }

      const sequence = ++requestSequence;
      clearResults();
      setStatus("Searching places…");
      const parameters = new URLSearchParams({ q: query });

      try {
        const response = await fetch(
          `${element.dataset.locationSearchUrl}?${parameters.toString()}`,
          { headers: { Accept: "application/json" } }
        );
        const payload = await response.json();
        if (sequence !== requestSequence) {
          return;
        }
        if (!response.ok) {
          throw new Error(payload.error || "The place search could not be completed.");
        }

        if (!payload.results.length) {
          setStatus("No places found. Try a nearby street, venue, or city.");
          return;
        }
        if (!resultsContainer) {
          selectPlace(payload.results[0]);
          return;
        }

        payload.results.forEach((place) => {
          const option = document.createElement("button");
          option.className = "map-search-result";
          option.type = "button";
          option.setAttribute("role", "option");

          const title = document.createElement("strong");
          title.textContent = place.name;
          const detail = document.createElement("span");
          detail.textContent = place.displayName;
          option.append(title, detail);
          option.addEventListener("click", () => selectPlace(place));
          resultsContainer.appendChild(option);
        });
        resultsContainer.hidden = false;
        setStatus(`${payload.results.length} places found. Select one to pin it on the map.`);
      } catch (error) {
        if (sequence === requestSequence) {
          setStatus(error.message || "The place search could not be completed.");
        }
      }
    };

    document.querySelectorAll(`[data-map-search="${element.id}"]`).forEach((button) => {
      button.addEventListener("click", searchPlaces);
    });
    if (searchInput) {
      searchInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          searchPlaces();
        }
      });
    }

    window.setTimeout(() => map.invalidateSize(), 0);
  });
})();
