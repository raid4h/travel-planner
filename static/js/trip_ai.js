/* =====================================================================
 * File: static/js/trip_ai.js
 * Purpose: Makes the "Fill with AI" box on the New trip page work.
 *          Loaded only by templates/trips/trip_form.html.
 * Contains:
 *   - Click handler: sends the sentence to /trips/ai-fill/ (JSON),
 *     then writes the answer into the trip form fields and interest
 *     chips. Nothing is saved - the user reviews the form and presses
 *     "Create trip" as usual.
 *   - Friendly messages for empty input, quota used up and network
 *     problems. The form always keeps working by hand.
 * Expected HTML (see templates/trips/trip_form.html):
 *   <div data-ai-fill data-url="...">
 *     <textarea data-ai-text>, <button data-ai-button>,
 *     <p data-ai-ok hidden>, <p data-ai-error hidden>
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
  var buttonLabel = button.textContent;

  // Plain fields that are filled by name.
  var FIELDS = [
    "title", "destination", "country", "start_date", "end_date",
    "travelers", "travel_style", "budget", "currency", "notes"
  ];

  function show(kind, message) {
    okMessage.hidden = kind !== "ok";
    errorMessage.hidden = kind !== "error";
    (kind === "ok" ? okMessage : errorMessage).textContent = message || "";
  }

  function setBusy(busy) {
    button.disabled = busy;
    textarea.disabled = busy;
    button.textContent = busy ? "Thinking…" : buttonLabel;
  }

  function fill(trip) {
    FIELDS.forEach(function (name) {
      var value = trip[name];
      var input = form.querySelector('[name="' + name + '"]');
      // Empty answers (e.g. no dates mentioned) keep whatever is already there.
      if (input && value !== "" && value !== null && value !== undefined) {
        input.value = value;
      }
    });

    var interests = trip.interests || [];
    var original = form.querySelector('[name="interests"]');
    if (original) original.value = interests.join(", ");
    var tagRoot = form.querySelector("[data-tag-input]");
    if (tagRoot) {
      tagRoot.dispatchEvent(new CustomEvent("tags:set", { detail: { tags: interests } }));
    }
  }

  function send() {
    var text = textarea.value.trim();
    if (text.length < 5) {
      show("error", "Type a sentence about your trip first.");
      return;
    }

    var token = form.querySelector('input[name="csrfmiddlewaretoken"]').value;
    show("none");
    setBusy(true);

    fetch(box.dataset.url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": token },
      body: JSON.stringify({ text: text })
    })
      .then(function (response) {
        return response.json().catch(function () {
          return { ok: false, error: "Something went wrong. Please try again." };
        });
      })
      .then(function (data) {
        if (data.ok) {
          fill(data.trip);
          show("ok", "Filled in. Please check everything, then press Create trip.");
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
})();