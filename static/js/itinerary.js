document.addEventListener("DOMContentLoaded", function () {
    const tripSelect = document.getElementById("tripSelect");
    const generateBtn = document.getElementById("generateBtn");
    const statusMessage = document.getElementById("statusMessage");
    const itineraryResult = document.getElementById("itineraryResult");

    if (!tripSelect || !generateBtn || !statusMessage || !itineraryResult) {
        return;
    }

    const STORAGE_KEY = "travelPlannerSelectedTripId";

    let currentPlan = null;
    let loadingRequest = 0;

    // =================================
    // 1. RESTORE SELECTED TRIP
    // =================================

    const savedTripId = localStorage.getItem(STORAGE_KEY);

    if (savedTripId) {
        const tripExists = Array.from(tripSelect.options).some(
            option => option.value === savedTripId
        );

        if (tripExists) {
            tripSelect.value = savedTripId;
        } else {
            localStorage.removeItem(STORAGE_KEY);
        }
    }

    // =================================
    // 2. LOAD SAVED ITINERARY
    // =================================

    async function loadExistingItinerary(tripId) {
        if (!tripId) {
            currentPlan = null;
            itineraryResult.innerHTML = "";
            statusMessage.textContent = "";
            return;
        }

        const requestId = ++loadingRequest;

        statusMessage.textContent = "Loading saved itinerary...";
        itineraryResult.innerHTML = "";

        try {
            const response = await fetch(
                `/api/itineraries/?trip_id=${encodeURIComponent(tripId)}`,
                {
                    method: "GET",
                    credentials: "same-origin"
                }
            );

            const data = await response.json();

            if (!response.ok) {
                throw new Error(
                    data.detail ||
                    data.error ||
                    "Failed to load saved itinerary."
                );
            }

            if (requestId !== loadingRequest) return;

            const plans = Array.isArray(data)
                ? data
                : Array.isArray(data.results)
                    ? data.results
                    : [];

            if (plans.length > 0) {
                currentPlan = plans[0];

                displayItinerary(currentPlan);

                statusMessage.textContent =
                    "Saved itinerary loaded successfully!";
            } else {
                currentPlan = null;
                itineraryResult.innerHTML = "";

                statusMessage.textContent =
                    "No saved itinerary found. Generate a new one.";
            }

        } catch (error) {
            if (requestId !== loadingRequest) return;

            console.error("Load Itinerary Error:", error);
            statusMessage.textContent = error.message;
        }
    }

    // =================================
    // 3. SAVE SELECTED TRIP
    // =================================

    tripSelect.addEventListener("change", function () {
        const selectedTripId = tripSelect.value;

        if (selectedTripId) {
            localStorage.setItem(STORAGE_KEY, selectedTripId);
        } else {
            localStorage.removeItem(STORAGE_KEY);
        }

        loadExistingItinerary(selectedTripId);
    });

    // =================================
    // 4. AUTO LOAD AFTER PAGE RETURN
    // =================================

    if (tripSelect.value) {
        localStorage.setItem(STORAGE_KEY, tripSelect.value);
        loadExistingItinerary(tripSelect.value);
    }

    // =================================
    // 5. GENERATE AI ITINERARY
    // =================================

    generateBtn.addEventListener("click", async function () {
        const tripId = tripSelect.value;

        if (!tripId) {
            statusMessage.textContent = "Please select a trip first.";
            return;
        }

        localStorage.setItem(STORAGE_KEY, tripId);

        generateBtn.disabled = true;
        generateBtn.textContent = "Generating...";

        statusMessage.textContent =
            "AI is preparing your itinerary...";

        itineraryResult.innerHTML = "";

        loadingRequest++;

        try {
            const response = await fetch("/api/itineraries/generate/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCookie("csrftoken")
                },
                credentials: "same-origin",
                body: JSON.stringify({
                    trip_id: tripId
                })
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(
                    data.error ||
                    data.detail ||
                    "Failed to generate itinerary."
                );
            }

            currentPlan = data.plan;

            displayItinerary(currentPlan);

            statusMessage.textContent =
                data.message || "Itinerary generated successfully!";

        } catch (error) {
            console.error("Itinerary Error:", error);
            statusMessage.textContent = error.message;

        } finally {
            generateBtn.disabled = false;
            generateBtn.textContent = "Generate AI Itinerary";
        }
    });

    // =================================
    // 6. DISPLAY ITINERARY
    // =================================

    function displayItinerary(plan) {
        itineraryResult.innerHTML = "";

        if (!plan || !Array.isArray(plan.items)) {
            statusMessage.textContent = "Invalid itinerary data.";
            return;
        }

        plan.items.sort(function (a, b) {
            const dayDifference =
                Number(a.day_number) - Number(b.day_number);

            if (dayDifference !== 0) return dayDifference;

            return Number(a.order ?? 0) - Number(b.order ?? 0);
        });

        // Heading

        const heading = document.createElement("h2");
        heading.className = "itinerary-heading";
        heading.textContent = "Your AI Generated Itinerary";

        itineraryResult.appendChild(heading);

        // =================================
        // 7. PDF DOWNLOAD
        // =================================

        const toolbar = document.createElement("div");
        toolbar.className = "itinerary-toolbar";

        const downloadButton = document.createElement("button");

        downloadButton.type = "button";
        downloadButton.textContent = "Download Itinerary PDF";
        downloadButton.className = "itinerary-download-btn";

        downloadButton.addEventListener("click", function () {
            if (!plan.id) {
                statusMessage.textContent = "Itinerary ID not found.";
                return;
            }

            statusMessage.textContent = "Preparing your PDF...";

            window.location.href =
                `/api/itineraries/${plan.id}/pdf/`;
        });

        toolbar.appendChild(downloadButton);
        itineraryResult.appendChild(toolbar);

        // =================================
        // 8. GROUP ACTIVITIES BY DAY
        // =================================

        const groupedDays = {};

        plan.items.forEach(function (item) {
            if (!groupedDays[item.day_number]) {
                groupedDays[item.day_number] = [];
            }

            groupedDays[item.day_number].push(item);
        });

        // Three-column grid container

        const daysGrid = document.createElement("div");
        daysGrid.className = "itinerary-days-grid";

        itineraryResult.appendChild(daysGrid);

        Object.keys(groupedDays)
            .sort((a, b) => Number(a) - Number(b))
            .forEach(function (dayNumber) {

                groupedDays[dayNumber].sort(function (a, b) {
                    return Number(a.order ?? 0) -
                        Number(b.order ?? 0);
                });

                // =================================
                // 9. DAY CARD
                // =================================

                const daySection = document.createElement("section");
                daySection.className = "itinerary-day-card";

                const dayTitle = document.createElement("h3");
                dayTitle.className = "itinerary-day-title";

                const dayIcon = document.createElement("span");
                dayIcon.className = "day-icon";
                dayIcon.textContent = "✈";

                const dayName = document.createElement("span");
                dayName.textContent = "Day " + dayNumber;

                const dayCount = document.createElement("span");
                dayCount.className = "day-count";
                dayCount.textContent =
                    groupedDays[dayNumber].length + " Activities";

                dayTitle.appendChild(dayIcon);
                dayTitle.appendChild(dayName);
                dayTitle.appendChild(dayCount);

                daySection.appendChild(dayTitle);

                let draggedCard = null;

                // =================================
                // 10. ACTIVITY CARDS
                // =================================

                groupedDays[dayNumber].forEach(function (activity) {

                    const card = document.createElement("div");
                    card.className = "itinerary-activity";
                    card.dataset.activityId = activity.id;

                    // Top row

                    const top = document.createElement("div");
                    top.className = "activity-top";

                    // Drag handle

                    const dragHandle = document.createElement("span");
                    dragHandle.className = "activity-drag";
                    dragHandle.textContent = "⠿";
                    dragHandle.title = "Drag to reorder";
                    dragHandle.draggable = true;

                    top.appendChild(dragHandle);

                    // Main activity information

                    const main = document.createElement("div");
                    main.className = "activity-main";

                    const title = document.createElement("h4");
                    title.className = "activity-title";
                    title.textContent = activity.title || "Untitled Activity";

                    const time = document.createElement("span");
                    time.className = "activity-time";
                    time.textContent = activity.time_block || "Time not specified";

                    main.appendChild(title);
                    main.appendChild(time);

                    top.appendChild(main);
                    card.appendChild(top);

                    // Location and cost

                    const meta = document.createElement("div");
                    meta.className = "activity-meta";

                    const locationBox = document.createElement("div");
                    locationBox.className = "activity-meta-item";

                    const locationLabel = document.createElement("span");
                    locationLabel.className = "activity-meta-label";
                    locationLabel.textContent = "LOCATION";

                    const locationValue = document.createElement("span");
                    locationValue.className = "activity-meta-value";
                    locationValue.textContent = activity.location || "Not specified";

                    locationBox.appendChild(locationLabel);
                    locationBox.appendChild(locationValue);

                    const costBox = document.createElement("div");
                    costBox.className = "activity-meta-item";

                    const costLabel = document.createElement("span");
                    costLabel.className = "activity-meta-label";
                    costLabel.textContent = "ESTIMATED COST";

                    const costValue = document.createElement("span");
                    costValue.className = "activity-meta-value";
                    costValue.textContent =
                        Number(activity.estimated_cost ?? 0).toFixed(2);

                    costBox.appendChild(costLabel);
                    costBox.appendChild(costValue);

                    meta.appendChild(locationBox);
                    meta.appendChild(costBox);

                    card.appendChild(meta);

                    // Description - hidden initially

                    const description = document.createElement("div");
                    description.className = "activity-description";
                    description.textContent =
                        activity.description || "No description available.";

                    card.appendChild(description);

                    // Action buttons

                    const actions = document.createElement("div");
                    actions.className = "activity-actions";

                    const detailsButton = document.createElement("button");
                    detailsButton.type = "button";
                    detailsButton.className = "activity-details-btn";
                    detailsButton.textContent = "View Details";

                    detailsButton.addEventListener("click", function () {
                        const isVisible =
                            description.classList.toggle("visible");

                        detailsButton.textContent =
                            isVisible ? "Hide Details" : "View Details";
                    });

                    const editButton = document.createElement("button");
                    editButton.type = "button";
                    editButton.className = "activity-edit-btn";
                    editButton.textContent = "Edit";

                    actions.appendChild(detailsButton);
                    actions.appendChild(editButton);

                    card.appendChild(actions);

                    // =================================
                    // 11. DRAG AND DROP
                    // =================================

                    dragHandle.addEventListener("dragstart", function (event) {
                        draggedCard = card;

                        event.dataTransfer.effectAllowed = "move";

                        event.dataTransfer.setData(
                            "text/plain",
                            String(activity.id)
                        );

                        card.style.opacity = "0.5";
                    });

                    dragHandle.addEventListener("dragend", function () {
                        card.style.opacity = "1";
                        draggedCard = null;
                    });

                    card.addEventListener("dragover", function (event) {
                        event.preventDefault();
                        event.dataTransfer.dropEffect = "move";
                    });

                    // =================================
                    // 12. SAVE REORDER
                    // =================================

                    card.addEventListener("drop", async function (event) {
                        event.preventDefault();

                        if (!draggedCard || draggedCard === card) {
                            return;
                        }

                        const originalCards = Array.from(
                            daySection.querySelectorAll("[data-activity-id]")
                        );

                        const originalOrder = originalCards.map(function (element) {
                            return Number(element.dataset.activityId);
                        });

                        const rect = card.getBoundingClientRect();

                        const insertAfter =
                            event.clientY > rect.top + rect.height / 2;

                        if (insertAfter) {
                            card.after(draggedCard);
                        } else {
                            card.before(draggedCard);
                        }

                        const dayCards = Array.from(
                            daySection.querySelectorAll("[data-activity-id]")
                        );

                        const items = dayCards.map(function (element, index) {
                            return {
                                id: Number(element.dataset.activityId),
                                order: index
                            };
                        });

                        try {
                            statusMessage.textContent =
                                "Saving new activity order...";

                            const response = await fetch(
                                "/api/itinerary-items/reorder/",
                                {
                                    method: "POST",
                                    headers: {
                                        "Content-Type": "application/json",
                                        "X-CSRFToken": getCookie("csrftoken")
                                    },
                                    credentials: "same-origin",
                                    body: JSON.stringify({
                                        items: items
                                    })
                                }
                            );

                            const data = await response.json();

                            if (!response.ok) {
                                throw new Error(
                                    data.error ||
                                    data.detail ||
                                    "Failed to reorder activities."
                                );
                            }

                            const orderMap = new Map(
                                items.map(item => [item.id, item.order])
                            );

                            plan.items.forEach(function (item) {
                                const id = Number(item.id);

                                if (orderMap.has(id)) {
                                    item.order = orderMap.get(id);
                                }
                            });

                            plan.items.sort(function (a, b) {
                                const dayDifference =
                                    Number(a.day_number) -
                                    Number(b.day_number);

                                if (dayDifference !== 0) {
                                    return dayDifference;
                                }

                                return Number(a.order ?? 0) -
                                    Number(b.order ?? 0);
                            });

                            statusMessage.textContent =
                                "Activities reordered successfully!";

                        } catch (error) {
                            console.error("Reorder Error:", error);
                            statusMessage.textContent = error.message;

                            const cardMap = new Map();

                            originalCards.forEach(function (element) {
                                cardMap.set(
                                    Number(element.dataset.activityId),
                                    element
                                );
                            });

                            originalOrder.forEach(function (id) {
                                const element = cardMap.get(id);

                                if (element) {
                                    daySection.appendChild(element);
                                }
                            });
                        }
                    });

                    // =================================
                    // 13. EDIT FORM
                    // =================================

                    const editForm = document.createElement("form");
                    editForm.className = "activity-edit-form";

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
                    saveButton.className = "activity-save-btn";
                    saveButton.textContent = "Save Changes";

                    const cancelButton = document.createElement("button");
                    cancelButton.type = "button";
                    cancelButton.className = "activity-cancel-btn";
                    cancelButton.textContent = "Cancel";

                    editForm.appendChild(titleInput);
                    editForm.appendChild(descriptionInput);
                    editForm.appendChild(locationInput);
                    editForm.appendChild(costInput);
                    editForm.appendChild(saveButton);
                    editForm.appendChild(cancelButton);

                    editButton.addEventListener("click", function () {
                        editForm.style.display = "block";
                        actions.style.display = "none";
                        description.classList.remove("visible");
                    });

                    cancelButton.addEventListener("click", function () {
                        editForm.style.display = "none";
                        actions.style.display = "flex";
                    });

                    // =================================
                    // 14. UPDATE ACTIVITY
                    // =================================

                    editForm.addEventListener("submit", async function (event) {
                        event.preventDefault();

                        const newTitle = titleInput.value.trim();
                        const newDescription = descriptionInput.value.trim();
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
                                    credentials: "same-origin",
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

                    card.appendChild(editForm);
                    daySection.appendChild(card);
                });

                daysGrid.appendChild(daySection);
            });
    }

    // =================================
    // 15. CREATE FORM INPUTS
    // =================================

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

        return input;
    }

    // =================================
    // 16. GET CSRF TOKEN
    // =================================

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