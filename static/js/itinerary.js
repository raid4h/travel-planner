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
    // 4. AUTO LOAD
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

            if (
                currentPlan &&
                !currentPlan.activities_budget &&
                data.activities_budget
            ) {
                currentPlan.activities_budget = data.activities_budget;
            }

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
    // 6. CURRENCY FORMATTING
    // =================================

    function getCurrency(plan) {
        if (plan?.activities_budget?.currency) {
            return plan.activities_budget.currency;
        }

        const selectedOption =
            tripSelect.options[tripSelect.selectedIndex];

        return (
            selectedOption?.dataset?.currency ||
            "BDT"
        ).toUpperCase();
    }

    function formatMoney(amount, currency) {
        const value = Number(amount ?? 0);

        if (!Number.isFinite(value)) {
            return `${currency} 0.00`;
        }

        try {
            return new Intl.NumberFormat("en", {
                style: "currency",
                currency: currency,
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            }).format(value);
        } catch (error) {
            return `${currency} ${value.toFixed(2)}`;
        }
    }

    // =================================
    // 7. CREATE ELEMENT
    // =================================

    function createElement(tag, className, text) {
        const element = document.createElement(tag);

        if (className) {
            element.className = className;
        }

        if (text !== undefined && text !== null) {
            element.textContent = text;
        }

        return element;
    }

    // =================================
    // 8. ACTIVITIES BUDGET SUMMARY
    // =================================

    function renderActivitiesBudget(plan, currency) {
        const budget = plan.activities_budget;

        if (!budget) {
            return null;
        }

        const recommended = Number(budget.recommended ?? 0);
        const estimated = Number(budget.estimated ?? 0);
        const remaining = Number(budget.remaining ?? 0);

        const percentage = Math.max(
            0,
            Math.min(
                100,
                Number(budget.percentage_used ?? 0)
            )
        );

        const card = createElement(
            "section",
            "activities-budget-summary"
        );

        card.style.cssText = `
            background: #f0fdf4;
            border: 1px solid #bbf7d0;
            border-radius: 14px;
            padding: 20px;
            margin: 18px 0 24px;
        `;

        const heading = createElement(
            "h3",
            "",
            "Recommended Activities Budget"
        );

        heading.style.cssText = `
            font-size: 19px;
            font-weight: 700;
            color: #166534;
            margin: 0 0 16px;
        `;

        card.appendChild(heading);

        const description = createElement(
            "p",
            "",
            "Based on Member 4's AI Budget Proposal"
        );

        description.style.cssText = `
            font-size: 13px;
            color: #4b5563;
            margin: 0 0 16px;
        `;

        card.appendChild(description);

        const grid = createElement("div", "");

        grid.style.cssText = `
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 12px;
        `;

        const budgetItems = [
            {
                label: "Recommended Budget",
                value: formatMoney(recommended, currency)
            },
            {
                label: "Estimated Activities Cost",
                value: formatMoney(estimated, currency)
            },
            {
                label: "Remaining Budget",
                value: formatMoney(remaining, currency)
            }
        ];

        budgetItems.forEach(function (item) {
            const box = createElement("div", "");

            box.style.cssText = `
                background: white;
                border-radius: 10px;
                padding: 14px;
            `;

            const label = createElement(
                "p",
                "",
                item.label
            );

            label.style.cssText = `
                color: #6b7280;
                font-size: 12px;
                margin: 0 0 8px;
            `;

            const value = createElement(
                "p",
                "",
                item.value
            );

            value.style.cssText = `
                color: #111827;
                font-size: 17px;
                font-weight: 700;
                margin: 0;
                overflow-wrap: anywhere;
            `;

            box.appendChild(label);
            box.appendChild(value);
            grid.appendChild(box);
        });

        card.appendChild(grid);

        const progressArea = createElement("div", "");

        progressArea.style.cssText = `
            margin-top: 18px;
        `;

        const progressLabel = createElement(
            "p",
            "",
            `Activities budget used: ${percentage.toFixed(1)}%`
        );

        progressLabel.style.cssText = `
            font-size: 13px;
            font-weight: 600;
            color: #166534;
            margin: 0 0 8px;
        `;

        const progressBackground = createElement("div", "");

        progressBackground.style.cssText = `
            width: 100%;
            height: 10px;
            background: #dcfce7;
            border-radius: 20px;
            overflow: hidden;
        `;

        const progressBar = createElement("div", "");

        progressBar.style.cssText = `
            width: ${percentage}%;
            height: 100%;
            background: #16a34a;
            border-radius: 20px;
            transition: width 0.3s ease;
        `;

        progressBackground.appendChild(progressBar);

        progressArea.appendChild(progressLabel);
        progressArea.appendChild(progressBackground);

        card.appendChild(progressArea);

        const note = createElement(
            "p",
            "",
            "This budget covers sightseeing and activity costs only. Food, transport and other categories are separate."
        );

        note.style.cssText = `
            font-size: 12px;
            color: #4b5563;
            line-height: 1.6;
            margin: 14px 0 0;
        `;

        card.appendChild(note);

        return card;
    }

    // =================================
    // 9. DISPLAY ITINERARY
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

        const currency = getCurrency(plan);

        const heading = createElement(
            "h2",
            "itinerary-heading",
            "Your AI Generated Itinerary"
        );

        itineraryResult.appendChild(heading);

        const budgetSummary = renderActivitiesBudget(
            plan,
            currency
        );

        if (budgetSummary) {
            itineraryResult.appendChild(budgetSummary);
        }

        const toolbar = createElement(
            "div",
            "itinerary-toolbar"
        );

        const downloadButton = createElement(
            "button",
            "itinerary-download-btn",
            "Download Itinerary PDF"
        );

        downloadButton.type = "button";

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

        const groupedDays = {};

        plan.items.forEach(function (item) {
            if (!groupedDays[item.day_number]) {
                groupedDays[item.day_number] = [];
            }

            groupedDays[item.day_number].push(item);
        });

        const daysGrid = createElement(
            "div",
            "itinerary-days-grid"
        );

        itineraryResult.appendChild(daysGrid);

        Object.keys(groupedDays)
            .sort((a, b) => Number(a) - Number(b))
            .forEach(function (dayNumber) {

                groupedDays[dayNumber].sort(function (a, b) {
                    return Number(a.order ?? 0) -
                        Number(b.order ?? 0);
                });

                const daySection = createElement(
                    "section",
                    "itinerary-day-card"
                );

                const dayTitle = createElement(
                    "h3",
                    "itinerary-day-title"
                );

                const dayIcon = createElement(
                    "span",
                    "day-icon",
                    "✈"
                );

                const dayName = createElement(
                    "span",
                    "",
                    "Day " + dayNumber
                );

                const dayCount = createElement(
                    "span",
                    "day-count",
                    groupedDays[dayNumber].length + " Activities"
                );

                dayTitle.appendChild(dayIcon);
                dayTitle.appendChild(dayName);
                dayTitle.appendChild(dayCount);

                daySection.appendChild(dayTitle);

                let draggedCard = null;
                // Activity cards

                groupedDays[dayNumber].forEach(function (activity) {

                    const card = createElement(
                        "div",
                        "itinerary-activity"
                    );

                    card.dataset.activityId = activity.id;

                    // Top row

                    const top = createElement(
                        "div",
                        "activity-top"
                    );

                    const dragHandle = createElement(
                        "span",
                        "activity-drag",
                        "⠿"
                    );

                    dragHandle.title = "Drag to reorder";
                    dragHandle.draggable = true;

                    top.appendChild(dragHandle);

                    const main = createElement(
                        "div",
                        "activity-main"
                    );

                    const title = createElement(
                        "h4",
                        "activity-title",
                        activity.title || "Untitled Activity"
                    );

                    const time = createElement(
                        "span",
                        "activity-time",
                        activity.time_block || "Time not specified"
                    );

                    main.appendChild(title);
                    main.appendChild(time);

                    top.appendChild(main);
                    card.appendChild(top);

                    // Activity type

                    const typeLabel = createElement(
                        "span",
                        "activity-type-label",
                        getActivityTypeLabel(activity.activity_type)
                    );

                    typeLabel.style.cssText = `
                        display: inline-block;
                        margin: 8px 0;
                        padding: 4px 10px;
                        border-radius: 20px;
                        background: #eff6ff;
                        color: #1d4ed8;
                        font-size: 11px;
                        font-weight: 600;
                    `;

                    card.appendChild(typeLabel);

                    // Location and cost

                    const meta = createElement(
                        "div",
                        "activity-meta"
                    );

                    const locationBox = createElement(
                        "div",
                        "activity-meta-item"
                    );

                    const locationLabel = createElement(
                        "span",
                        "activity-meta-label",
                        "LOCATION"
                    );

                    const locationValue = createElement(
                        "span",
                        "activity-meta-value",
                        activity.location || "Not specified"
                    );

                    locationBox.appendChild(locationLabel);
                    locationBox.appendChild(locationValue);

                    const costBox = createElement(
                        "div",
                        "activity-meta-item"
                    );

                    const costLabel = createElement(
                        "span",
                        "activity-meta-label",
                        "ESTIMATED COST"
                    );

                    const costValue = createElement(
                        "span",
                        "activity-meta-value",
                        formatMoney(activity.estimated_cost, currency)
                    );

                    costBox.appendChild(costLabel);
                    costBox.appendChild(costValue);

                    meta.appendChild(locationBox);
                    meta.appendChild(costBox);

                    card.appendChild(meta);

                    // Description

                    const description = createElement(
                        "div",
                        "activity-description",
                        activity.description || "No description available."
                    );

                    card.appendChild(description);

                    // Action buttons

                    const actions = createElement(
                        "div",
                        "activity-actions"
                    );

                    const detailsButton = createElement(
                        "button",
                        "activity-details-btn",
                        "View Details"
                    );

                    detailsButton.type = "button";

                    detailsButton.addEventListener("click", function () {
                        const isVisible =
                            description.classList.toggle("visible");

                        detailsButton.textContent =
                            isVisible ? "Hide Details" : "View Details";
                    });

                    const editButton = createElement(
                        "button",
                        "activity-edit-btn",
                        "Edit"
                    );

                    editButton.type = "button";

                    actions.appendChild(detailsButton);
                    actions.appendChild(editButton);

                    card.appendChild(actions);

                    // =================================
                    // DRAG AND DROP
                    // =================================

                    dragHandle.addEventListener(
                        "dragstart",
                        function (event) {
                            draggedCard = card;

                            event.dataTransfer.effectAllowed = "move";

                            event.dataTransfer.setData(
                                "text/plain",
                                String(activity.id)
                            );

                            card.style.opacity = "0.5";
                        }
                    );

                    dragHandle.addEventListener(
                        "dragend",
                        function () {
                            card.style.opacity = "1";
                            draggedCard = null;
                        }
                    );

                    card.addEventListener(
                        "dragover",
                        function (event) {
                            event.preventDefault();
                            event.dataTransfer.dropEffect = "move";
                        }
                    );

                    // Save reorder

                    card.addEventListener(
                        "drop",
                        async function (event) {
                            event.preventDefault();

                            if (!draggedCard || draggedCard === card) {
                                return;
                            }

                            const originalCards = Array.from(
                                daySection.querySelectorAll(
                                    "[data-activity-id]"
                                )
                            );

                            const originalOrder = originalCards.map(
                                element =>
                                    Number(element.dataset.activityId)
                            );

                            const rect = card.getBoundingClientRect();

                            const insertAfter =
                                event.clientY > rect.top + rect.height / 2;

                            if (insertAfter) {
                                card.after(draggedCard);
                            } else {
                                card.before(draggedCard);
                            }

                            const dayCards = Array.from(
                                daySection.querySelectorAll(
                                    "[data-activity-id]"
                                )
                            );

                            const items = dayCards.map(
                                function (element, index) {
                                    return {
                                        id: Number(element.dataset.activityId),
                                        order: index
                                    };
                                }
                            );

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
                                    items.map(item => [
                                        item.id,
                                        item.order
                                    ])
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
                        }
                    );

                    // =================================
                    // EDIT FORM
                    // =================================

                    const editForm = createElement(
                        "form",
                        "activity-edit-form"
                    );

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

                    const saveButton = createElement(
                        "button",
                        "activity-save-btn",
                        "Save Changes"
                    );

                    saveButton.type = "submit";

                    const cancelButton = createElement(
                        "button",
                        "activity-cancel-btn",
                        "Cancel"
                    );

                    cancelButton.type = "button";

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
                    // UPDATE ACTIVITY
                    // =================================

                    editForm.addEventListener(
                        "submit",
                        async function (event) {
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
                                    const errorMessage =
                                        data.estimated_cost ||
                                        data.detail ||
                                        data.error ||
                                        "Failed to update activity.";

                                    throw new Error(
                                        Array.isArray(errorMessage)
                                            ? errorMessage.join(" ")
                                            : errorMessage
                                    );
                                }

                                activity.title = newTitle;
                                activity.description = newDescription;
                                activity.location = newLocation;
                                activity.estimated_cost = newCost;

                                // Use updated summary returned by backend.
                                if (data.activities_budget) {
                                    plan.activities_budget =
                                        data.activities_budget;
                                } else {
                                    updateActivitiesBudget(plan);
                                }

                                displayItinerary(plan);

                                statusMessage.textContent =
                                    "Activity updated successfully!";

                            } catch (error) {
                                console.error(
                                    "Activity Update Error:",
                                    error
                                );

                                statusMessage.textContent = error.message;

                                saveButton.disabled = false;
                                saveButton.textContent = "Save Changes";
                            }
                        }
                    );

                    card.appendChild(editForm);
                    daySection.appendChild(card);
                });

                daysGrid.appendChild(daySection);
            });
    }

    // =================================
    // 10. UPDATE BUDGET SUMMARY
    // =================================

    function updateActivitiesBudget(plan) {
        if (!plan?.activities_budget || !Array.isArray(plan.items)) {
            return;
        }

        const budget = plan.activities_budget;

        const recommended = Number(budget.recommended ?? 0);

        const estimated = plan.items
            .filter(item =>
                ["activity", "sightseeing"].includes(
                    String(item.activity_type || "").toLowerCase()
                )
            )
            .reduce(
                (total, item) =>
                    total + Number(item.estimated_cost ?? 0),
                0
            );

        const remaining = recommended - estimated;

        budget.estimated = estimated.toFixed(2);
        budget.remaining = remaining.toFixed(2);

        budget.percentage_used = recommended > 0
            ? Number(((estimated / recommended) * 100).toFixed(1))
            : 0;
    }

    // =================================
    // 11. ACTIVITY TYPE LABEL
    // =================================

    function getActivityTypeLabel(type) {
        const labels = {
            food: "Food",
            sightseeing: "Sightseeing",
            activity: "Activity",
            transport: "Transport",
            rest: "Rest",
            other: "Other"
        };

        const normalized = String(type || "other").toLowerCase();

        return labels[normalized] || "Other";
    }

    // =================================
    // 12. CREATE FORM INPUTS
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
    // 13. GET CSRF TOKEN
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