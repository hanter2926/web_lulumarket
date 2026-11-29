document.addEventListener("DOMContentLoaded", () => {
    const button = document.querySelector("[data-use-current-location]");
    const latitudeInput = document.querySelector("[data-latitude]");
    const longitudeInput = document.querySelector("[data-longitude]");
    const status = document.querySelector("[data-location-status]");

    if (!button || !latitudeInput || !longitudeInput || !status) {
        return;
    }

    if (latitudeInput.value && longitudeInput.value) {
        status.textContent = "Shop coordinates are set. Confirm the address above.";
    }

    if (!navigator.geolocation) {
        button.disabled = true;
        status.textContent =
            "Current location is not available in this browser. Enter the address manually.";
        return;
    }

    button.addEventListener("click", () => {
        button.disabled = true;
        button.textContent = "Finding location...";
        status.textContent =
            "Allow location access in your browser to capture this shop's coordinates.";

        navigator.geolocation.getCurrentPosition(
            (position) => {
                latitudeInput.value = position.coords.latitude.toFixed(6);
                longitudeInput.value = position.coords.longitude.toFixed(6);
                button.disabled = false;
                button.textContent = "Update current location";
                status.textContent =
                    `Location saved with approximately ${Math.round(position.coords.accuracy)}m accuracy. ` +
                    "Confirm the street address before saving.";
            },
            (error) => {
                const errorMessages = {
                    1: "Location permission was denied. You can still enter the address manually.",
                    2: "The device could not determine a location. Try again or enter the address manually.",
                    3: "Location request timed out. Try again or enter the address manually.",
                };
                status.textContent =
                    errorMessages[error.code] ||
                    "Could not read the current location. Enter the address manually.";
                button.disabled = false;
                button.textContent = "Try current location again";
            },
            {
                enableHighAccuracy: true,
                timeout: 15000,
                maximumAge: 0,
            },
        );
    });
});
