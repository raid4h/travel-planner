/* =====================================================================
 * File: static/js/trip_ai.js
 * Purpose: Makes the "AI" box on the trip form work (New trip AND Edit
 *          trip). Loaded only by templates/trips/trip_form.html.
 * Contains:
 *   - Two modes, chosen automatically:
 *       FILL   (the form has no destination yet): your sentence creates
 *              the trip, e.g. "5 days in Tokyo, 2 people, luxury".
 *       REFINE (the form already has a destination): your sentence is a
 *              change to what is there, e.g. "make it luxury and add 2
 *              days". The current form values are sent along with it.
 *     The button and the hint text change to match the mode.
 *   - Click handler: sends {text, current} to /trips/ai-fill/ (JSON),
 *     then writes the answer into the trip form fields and interest
 *     chips. Nothing is saved - the user reviews the form and presses
 *     the normal Create / Save button.
 *   - Friendly messages for empty input, quota used up and network
 *     problems. The form always keeps working by hand.
 * Expected HTML (see templates/trips/trip_form.html):
 *   <div data-ai-fill data-url="...">
 *     <textarea data-ai-text>, <button data-ai-button>,
 *     <p data-ai-ok hidden>, <p data-ai-error hidden>,
 *     any element with data-fill-text="..." data-refine-text="..."
 *     (its text is swapped to match the mode)
 *   </div>
 * ===================================================================== */

(function () {
  "use strict";

  var box = document.querySelector("[data-ai-fill]");
  if (!box) return;

  // The trip form is the one that contains the "destination" field. (Do not
  // pick "the first form with a CSRF token": the navbar's Logout form has one too.)
  var destination = document.querySelector('input[name="destination"]');
  var form = destination ? destination.closest("form") : null;
  if (!form) return;

  var textarea = box.querySelector("[data-ai-text]");
  var button = box.querySelector("[data-ai-button]");
  var okMessage = box.querySelector("[data-ai-ok]");
  var errorMessage = box.querySelector("[data-ai-error]");

  // Plain fields that are filled by name.
  var FIELDS = [
    "title", "destination", "country", "start_date", "end_date",
    "travelers", "travel_style", "budget", "currency", "notes"
  ];

  var busy = false;

  function field(name) {
    return form.querySelector('[name="' + name + '"]');
  }

  /* ---------------------------------------------------------------
   * Mode: FILL (empty form) or REFINE (form already has a trip)
   * --------------------------------------------------------------- */
  function isRefine() {
    return destination.value.trim() !== "";
  }

  function updateMode() {
    var refine = isRefine();
    button.textContent = busy ? "Thinking…" : (refine ? "Refine with AI" : "Fill with AI");
    textarea.placeholder = refine
      ? "What should change? e.g. make it luxury and add 2 days"
      : "Where, when, how many people, what you like…";
    box.querySelectorAll("[data-fill-text]").forEach(function (el) {
      el.textContent = refine ? el.dataset.refineText : el.dataset.fillText;
    });
  }

  // The values that are in the form right now (sent so the AI can change them).
  function currentTrip() {
    var current = {};
    FIELDS.forEach(function (name) {
      var input = field(name);
      current[name] = input ? input.value : "";
    });
    var interests = field("interests");
    current.interests = interests && interests.value
      ? interests.value.split(",").map(function (t) { return t.trim(); }).filter(Boolean)
      : [];
    return current;
  }

  /* ---------------------------------------------------------------
   * Messages and busy state
   * --------------------------------------------------------------- */
  function show(kind, message) {
    okMessage.hidden = kind !== "ok";
    errorMessage.hidden = kind !== "error";
    (kind === "ok" ? okMessage : errorMessage).textContent = message || "";
  }

  function setBusy(value) {
    busy = value;
    button.disabled = value;
    textarea.disabled = value;
    updateMode();
  }

  /* ---------------------------------------------------------------
   * Writing the AI's answer into the form
   * --------------------------------------------------------------- */
  function fill(trip) {
    FIELDS.forEach(function (name) {
      var value = trip[name];
      var input = field(name);
      // Empty answers (e.g. no dates mentioned) keep whatever is already there.
      if (input && value !== "" && value !== null && value !== undefined) {
        input.value = value;
      }
    });

    var interests = trip.interests || [];
    var original = field("interests");
    if (original) original.value = interests.join(", ");
    var tagRoot = form.querySelector("[data-tag-input]");
    if (tagRoot) {
      tagRoot.dispatchEvent(new CustomEvent("tags:set", { detail: { tags: interests } }));
    }
  }

  /* ---------------------------------------------------------------
   * Sending
   * --------------------------------------------------------------- */
  function send() {
    var text = textarea.value.trim();
    if (text.length < 5) {
      show("error", isRefine()
        ? "Type what you want to change first, e.g. make it luxury."
        : "Type a sentence about your trip first.");
      return;
    }

    var refine = isRefine();
    var payload = { text: text };
    if (refine) payload.current = currentTrip();

    var token = form.querySelector('input[name="csrfmiddlewaretoken"]').value;
    show("none");
    setBusy(true);

    fetch(box.dataset.url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": token },
      body: JSON.stringify(payload)
    })
      .then(function (response) {
        return response.json().catch(function () {
          return { ok: false, error: "Something went wrong. Please try again." };
        });
      })
      .then(function (data) {
        if (data.ok) {
          fill(data.trip);
          textarea.value = "";   // ready for the next change
          show("ok", (refine ? "Updated. " : "Filled in. ") +
            "Check the form below. You can ask for another change, or save the trip.");
        } else {
          show("error", data.error || "Something went wrong. Please try again.");
        }
      })
      .catch(function () {
        show("error", "Could not reach the server. Check your internet and try again.");
      })
      .then(function () { setBusy(false); });
  }

  button.addEventListener("click", send);

  // Ctrl+Enter (or Cmd+Enter) in the box does the same as the button.
  textarea.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      send();
    }
  });

  // Typing a destination by hand also switches the button to "Refine".
  destination.addEventListener("input", updateMode);

  updateMode();
})();