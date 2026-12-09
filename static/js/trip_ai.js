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
 *   - Voice input: a "Speak" button (English or Bangla). What you say is
 *     written into the box and then sent exactly like typed text, in
 *     either mode. It uses the browser's own speech recognition
 *     (Chrome / Edge), so the button only appears where that exists.
 *     No audio is sent to our server.
 * Expected HTML (see templates/trips/trip_form.html):
 *   <div data-ai-fill data-url="...">
 *     <textarea data-ai-text>, <button data-ai-button>,
 *     <button data-ai-mic>, <select data-ai-lang>,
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
  var micButton = box.querySelector("[data-ai-mic]");
  var langSelect = box.querySelector("[data-ai-lang]");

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
    if (micButton) micButton.disabled = value;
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

  /* ---------------------------------------------------------------
   * Voice input (browser speech recognition)
   * --------------------------------------------------------------- */
  var Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

  var SPEECH_ERRORS = {
    "not-allowed": "Microphone is blocked. Allow it with the lock icon in the address bar, then try again.",
    "service-not-allowed": "Microphone is blocked. Allow it with the lock icon in the address bar, then try again.",
    "no-speech": "I did not hear anything. Click Speak and try again.",
    "audio-capture": "No microphone was found on this computer.",
    "network": "Speech recognition needs an internet connection.",
    "language-not-supported": "This browser cannot understand that language."
  };

  function initVoice() {
    if (!Recognition || !micButton || !langSelect) return;  // buttons stay hidden

    micButton.classList.remove("hidden");
    langSelect.classList.remove("hidden");

    try {  // remember the chosen language
      var saved = localStorage.getItem("trip-ai-lang");
      if (saved && langSelect.querySelector('option[value="' + saved + '"]')) langSelect.value = saved;
    } catch (e) { /* storage blocked: fine */ }
    langSelect.addEventListener("change", function () {
      try { localStorage.setItem("trip-ai-lang", langSelect.value); } catch (e) { /* ignore */ }
    });

    var recognition = null;
    var listening = false;

    function setListening(on) {
      listening = on;
      micButton.setAttribute("aria-pressed", on ? "true" : "false");
      micButton.textContent = on ? "\u25A0 Stop" : "\uD83C\uDFA4 Speak";
      langSelect.disabled = on;
      button.disabled = on;
    }

    micButton.addEventListener("click", function () {
      if (listening) { recognition.stop(); return; }

      var baseText = textarea.value.trim();
      var heard = "";
      var failed = false;

      recognition = new Recognition();
      recognition.lang = langSelect.value;
      recognition.interimResults = true;   // show the words while you speak
      recognition.continuous = false;      // stops by itself after a pause
      recognition.maxAlternatives = 1;

      recognition.onstart = function () {
        setListening(true);
        show("ok", isRefine()
          ? "Listening… say what to change."
          : "Listening… describe your trip.");
      };

      recognition.onresult = function (event) {
        var text = "";
        for (var i = 0; i < event.results.length; i++) text += event.results[i][0].transcript;
        heard = text.trim();
        textarea.value = (baseText ? baseText + " " : "") + heard;
      };

      recognition.onerror = function (event) {
        if (event.error === "aborted") return;
        failed = true;
        show("error", SPEECH_ERRORS[event.error] || "Speech recognition failed. Please try again or type it.");
      };

      recognition.onend = function () {
        setListening(false);
        if (failed) return;
        if (heard.length >= 5) {
          send();                            // same path as clicking the main button
        } else {
          show("error", "I did not hear anything. Click Speak and try again.");
        }
      };

      try {
        recognition.start();
      } catch (e) {
        show("error", "Could not start the microphone. Please try again.");
      }
    });
  }

  initVoice();
  updateMode();
})();