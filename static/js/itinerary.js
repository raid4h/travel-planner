document.addEventListener("DOMContentLoaded", function () {
    const tripSelect = document.getElementById("tripSelect");
    const generateBtn = document.getElementById("generateBtn");
    const statusMessage = document.getElementById("statusMessage");
    const itineraryResult = document.getElementById("itineraryResult");

    if (!tripSelect || !generateBtn) {
        return;
    }

    generateBtn.addEventListener("click", async function () {
        const tripId = tripSelect.value;

        if (!tripId) {
            statusMessage.textContent = "Please select a trip first.";
            return;
        }

        generateBtn.disabled = true;
        generateBtn.textContent = "Generating...";
        statusMessage.textContent = "AI is preparing your itinerary...";
        itineraryResult.innerHTML = "";

        try {
            const response = await fetch("/api/itineraries/generate/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCookie("csrftoken")
                },
                body: JSON.stringify({
                    trip_id: tripId
                })
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(
                    data.error || "Failed to generate itinerary."
                );
            }

            statusMessage.textContent = data.message;
            displayItinerary(data.plan);

        } catch (error) {
            console.error("Itinerary Error:", error);
            statusMessage.textContent = error.message;

        } finally {
            generateBtn.disabled = false;
            generateBtn.textContent = "Generate AI Itinerary";
        }
    });

    // Display Itinerary
    function displayItinerary(plan) {
        itineraryResult.innerHTML = "";

        const heading = document.createElement("h2");
        heading.className = "mb-6 text-2xl font-bold text-gray-900";
        heading.textContent = "Your AI Generated Itinerary";

        itineraryResult.appendChild(heading);

        const groupedDays = {};

        plan.items.forEach(function (item) {
            if (!groupedDays[item.day_number]) {
                groupedDays[item.day_number] = [];
            }

            groupedDays[item.day_number].push(item);
        });

        Object.keys(groupedDays)
            .sort((a, b) => Number(a) - Number(b))
            .forEach(function (dayNumber) {

                const daySection = document.createElement("section");

                daySection.className =
                    "mb-6 rounded-xl border bg-white p-6 shadow-sm";

                const dayTitle = document.createElement("h3");

                dayTitle.className =
                    "mb-4 text-xl font-bold text-blue-700";

                dayTitle.textContent = "Day " + dayNumber;

                daySection.appendChild(dayTitle);

                groupedDays[dayNumber].forEach(function (activity) {

                    const card = document.createElement("div");

                    card.className =
                        "mb-4 rounded-lg border border-gray-200 p-4";

                    // Activity Information
                    const details = document.createElement("div");

                    const title = document.createElement("h4");
                    title.className = "font-semibold text-gray-900";
                    title.textContent = activity.title;

                    const time = document.createElement("p");
                    time.className = "mt-1 text-sm text-blue-600";
                    time.textContent = activity.time_block;

                    const description = document.createElement("p");
                    description.className = "mt-2 text-gray-600";
                    description.textContent = activity.description;

                    const location = document.createElement("p");
                    location.className = "mt-2 text-sm text-gray-700";
                    location.textContent =
                        "Location: " + activity.location;

                    const cost = document.createElement("p");
                    cost.className =
                        "mt-1 text-sm font-medium text-gray-800";

                    cost.textContent =
                        "Estimated Cost: " + activity.estimated_cost;

                    details.appendChild(title);
                    details.appendChild(time);
                    details.appendChild(description);
                    details.appendChild(location);
                    details.appendChild(cost);

                    // Edit Button
                    const editButton = document.createElement("button");

                    editButton.type = "button";
                    editButton.textContent = "Edit Activity";

                    editButton.className =
                        "mt-4 rounded-lg bg-blue-600 px-4 py-2 text-white hover:bg-blue-700";

                    // Inline Edit Form
                    const editForm = document.createElement("form");

                    editForm.className = "mt-4 space-y-3";
                    editForm.style.display = "none";

                    const titleInput = createInput(
                        "text",
                        "Activity Title",
                        activity.title
                    );

                    const descriptionInput = createInput(
                        "textarea",
                        "Description",
                        activity.description
                    );

                    const locationInput = createInput(
                        "text",
                        "Location",
                        activity.location
                    );

                    const costInput = createInput(
                        "number",
                        "Estimated Cost",
                        activity.estimated_cost
                    );

                    costInput.min = "0";
                    costInput.step = "0.01";

                    const saveButton = document.createElement("button");
                    saveButton.type = "submit";
                    saveButton.textContent = "Save Changes";

                    saveButton.className =
                        "rounded-lg bg-green-600 px-4 py-2 text-white hover:bg-green-700";

                    const cancelButton = document.createElement("button");
                    cancelButton.type = "button";
                    cancelButton.textContent = "Cancel";

                    cancelButton.className =
                        "ml-2 rounded-lg bg-gray-500 px-4 py-2 text-white hover:bg-gray-600";

                    editForm.appendChild(titleInput);
                    editForm.appendChild(descriptionInput);
                    editForm.appendChild(locationInput);
                    editForm.appendChild(costInput);
                    editForm.appendChild(saveButton);
                    editForm.appendChild(cancelButton);

                    // Open Edit Form
                    editButton.addEventListener("click", function () {
                        details.style.display = "none";
                        editButton.style.display = "none";
                        editForm.style.display = "block";
                    });

                    // Cancel Editing
                    cancelButton.addEventListener("click", function () {
                        editForm.style.display = "none";
                        details.style.display = "block";
                        editButton.style.display = "inline-block";
                    });

                    // Save Updated Activity
                    editForm.addEventListener("submit", async function (event) {
                        event.preventDefault();

                        const newTitle = titleInput.value.trim();
                        const newDescription =
                            descriptionInput.value.trim();
                        const newLocation = locationInput.value.trim();
                        const newCost = Number(costInput.value);

                        if (
                            !newTitle ||
                            !newDescription ||
                            !newLocation ||
                            costInput.value.trim() === "" ||
                            !Number.isFinite(newCost) ||
                            newCost < 0
                        ) {
                            statusMessage.textContent =
                                "Please enter valid activity information.";
                            return;
                        }

                        if (!activity.id) {
                            statusMessage.textContent =
                                "Activity ID is missing.";
                            return;
                        }

                        saveButton.disabled = true;
                        saveButton.textContent = "Saving...";

                        try {
                            const response = await fetch(
                                `/api/itinerary-items/${activity.id}/`,
                                {
                                    method: "PUT",
                                    headers: {
                                        "Content-Type": "application/json",
                                        "X-CSRFToken": getCookie("csrftoken")
                                    },
                                    body: JSON.stringify({
                                        title: newTitle,
                                        description: newDescription,
                                        location: newLocation,
                                        estimated_cost: newCost
                                    })
                                }
                            );

                            const data = await response.json();

                            if (!response.ok) {
                                throw new Error(
                                    data.detail ||
                                    data.error ||
                                    JSON.stringify(data) ||
                                    "Failed to update activity."
                                );
                            }

                            activity.title = newTitle;
                            activity.description = newDescription;
                            activity.location = newLocation;
                            activity.estimated_cost = newCost;

                            displayItinerary(plan);

                            statusMessage.textContent =
                                "Activity updated successfully!";

                        } catch (error) {
                            console.error("Activity Update Error:", error);
                            statusMessage.textContent = error.message;

                            saveButton.disabled = false;
                            saveButton.textContent = "Save Changes";
                        }
                    });

                    card.appendChild(details);
                    card.appendChild(editButton);
                    card.appendChild(editForm);

                    daySection.appendChild(card);
                });

                itineraryResult.appendChild(daySection);
            });
    }

    // Create Form Inputs
    function createInput(type, placeholder, value) {

        let input;

        if (type === "textarea") {
            input = document.createElement("textarea");
            input.rows = 3;
        } else {
            input = document.createElement("input");
            input.type = type;
        }

        input.placeholder = placeholder;
        input.value = value ?? "";

        input.required = true;

        input.className =
            "w-full rounded-lg border border-gray-300 p-3 text-gray-800";

        return input;
    }

    // Get CSRF Token
    function getCookie(name) {
        const cookies = document.cookie.split(";");

        for (let cookie of cookies) {
            cookie = cookie.trim();

            if (cookie.startsWith(name + "=")) {
                return decodeURIComponent(
                    cookie.substring(name.length + 1)
                );
            }
        }

        return "";
    }
});