/* ============================================================================
   static/js/hotels.js            (Raidah: Destinations / Map / Weather)

   FRONTEND part of the hotel recommendations AND saved hotels.

   TWO LISTS ON THE PAGE
   1. "Hotels near this place"  (temporary, found by searching)
        destinations.js calls HotelPanel.load(place) after a search. We then:
          - show a loading animation while we wait
          - ask OUR Django API:  GET /api/destinations/hotels/?lat=..&lon=..&trip=..
            (Django asks OpenStreetMap for hotels and filters them by the trip budget)
          - fill the list (the user can sort it and filter it by stars)
          - put purple "H" markers on the map
   2. "Saved hotels"            (kept in PostgreSQL, table destinations_savedhotel)
        - Save button  -> POST   /api/saved-hotels/
        - bin button   -> DELETE /api/saved-hotels/<id>/
        - on page open -> GET    /api/saved-hotels/   (or ?trip=<id> inside a trip)
        Saved hotels get amber star markers on the map.

   LIST <-> MAP LINK
   Clicking a hotel in a list moves the map to it. Clicking a marker on the map
   highlights its row in the list and scrolls the list to it.

   THE STATES OF THE SEARCH LIST
     - hotels              -> the hotels that fit the budget
     - "No hotels within your budget." -> hotels exist but all cost too much (nothing shown)
     - "No hotels found near ..."      -> OpenStreetMap knows no hotels there
     - an error message                -> the service was unreachable

   Every price is an ESTIMATE (OpenStreetMap has no real prices); the page says so.
   ============================================================================ */
const HotelPanel = (function () {
  const { el, svg, api } = DestUtils;

  const SAVED_API = '/api/saved-hotels/';

  const page = document.getElementById('dest-page');
  // The trip the user came from (empty when the page was opened without a trip).
  const TRIP_ID = page.dataset.tripId;

  // The HTML elements we control (defined in search.html).
  const section = document.getElementById('hotels-section');
  const subtitle = document.getElementById('hotels-subtitle');
  const messageBox = document.getElementById('hotels-message');
  const controls = document.getElementById('hotels-controls');   // the sort + filter row
  const sortSelect = document.getElementById('hotels-sort');
  const starsSelect = document.getElementById('hotels-stars');
  const countLine = document.getElementById('hotels-count');
  const infoText = document.getElementById('hotels-info-text'); // the "How are prices estimated?" text
  const list = document.getElementById('hotels-list');
  const savedList = document.getElementById('saved-hotels-list');
  const savedCount = document.getElementById('saved-hotels-count');
  const savedMessage = document.getElementById('saved-hotels-message');

  // The page's memory:
  let latestRequest = 0;      // makes sure an OLD answer never overwrites a newer one
  let saved = [];             // hotels stored in the database
  let allHotels = [];         // EVERY hotel the server returned for the current search
  let currency = 'USD';       // the currency of those hotels' prices
  let sortBy = 'distance';    // current sort: 'distance' | 'price' | 'stars'
  let minStars = 0;           // current filter: 0 = any rating
  let activeId = null;        // the hotel highlighted in the lists (clicked row or marker)

  const STAR_ICON = '<path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z"/>';
  const EXTERNAL_ICON = '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>';
  const PLUS_ICON = '<path d="M5 12h14M12 5v14"/>';
  const CHECK_ICON = '<path d="M20 6 9 17l-5-5"/>';
  const TRASH_ICON = '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>';
  const SPINNER_ICON = '<path d="M21 12a9 9 0 1 1-6.2-8.55"/>';

  // Classes every list row shares, and the extra class that highlights the active row.
  const ROW_CLASSES = '-mx-2 flex items-center justify-between gap-3 rounded-lg border-t border-slate-100 px-2 py-3';
  const ACTIVE_CLASS = 'bg-violet-50';

  // 90 + "USD" -> "$90". If the browser does not know the currency code, fall back to "BDT 90".
  function formatMoney(amount, code) {
    try {
      return new Intl.NumberFormat(undefined, {
        style: 'currency', currency: code, maximumFractionDigits: 0,
      }).format(amount);
    } catch (error) {
      return code + ' ' + Math.round(amount);
    }
  }

  // Only ever put http(s) addresses into a link (the data comes from the public).
  function isSafeUrl(url) {
    return typeof url === 'string' && /^https?:\/\//i.test(url);
  }

  // A saved hotel from the database has slightly different field names than a
  // search result. This turns it into the same shape so one set of functions can show both.
  function toView(row) {
    return {
      id: row.osm_id, name: row.name, stars: row.stars, address: row.address,
      website: row.website, maps_url: row.maps_url, latitude: row.latitude,
      longitude: row.longitude, price_per_night: Number(row.price_per_night),
      currency: row.currency, distance_km: null,
    };
  }

  function findSaved(hotel) {
    return saved.find((row) => row.osm_id === hotel.id);
  }

  // The button that opens the hotel's own website. If OpenStreetMap does not
  // know the website we link to a Google Maps search for the hotel instead.
  // compact = true gives a short label ("Website" / "Map") for tight spaces like the saved list.
  function makeLinkButton(hotel, extraClasses, compact) {
    const hasWebsite = isSafeUrl(hotel.website);
    const link = el('a',
      'inline-flex flex-none items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold ' +
      (hasWebsite ? 'bg-blue-600 text-white hover:bg-blue-700'
                  : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50') +
      ' ' + (extraClasses || ''));
    link.href = hasWebsite ? hotel.website : hotel.maps_url;
    link.target = '_blank';              // open in a new tab
    link.rel = 'noopener noreferrer';    // safety: the new page cannot control ours
    link.title = hasWebsite ? 'Open the hotel website' : 'Search this hotel on Google Maps';
    const label = compact ? (hasWebsite ? 'Website' : 'Map')
                          : (hasWebsite ? 'Visit website' : 'View on Google Maps');
    link.append(label, svg(EXTERNAL_ICON, 'h-3.5 w-3.5'));
    return link;
  }

  // "~$90 / night (est.)"
  function priceText(hotel, code) {
    return '~' + formatMoney(hotel.price_per_night, hotel.currency || code) + ' / night (est.)';
  }

  // The little white box that opens when you click a hotel marker on the map.
  function buildPopup(hotel, code) {
    const box = el('div', 'text-sm');
    box.appendChild(el('div', 'font-bold', hotel.name));
    const details = [priceText(hotel, code)];
    if (hotel.stars) details.push(hotel.stars + '-star');
    if (hotel.distance_km !== null && hotel.distance_km !== undefined) details.push(hotel.distance_km + ' km away');
    box.appendChild(el('div', 'mt-1 text-xs text-slate-600', details.join(' · ')));
    if (hotel.address) box.appendChild(el('div', 'mt-1 text-xs text-slate-500', hotel.address));
    box.appendChild(makeLinkButton(hotel, 'mt-2'));
    return box;
  }

  // The stars + price line shown under a hotel's name.
  function makeMeta(hotel, code) {
    const meta = el('div', 'flex items-center gap-1.5 text-xs text-slate-500');
    if (hotel.stars) {
      const stars = el('span', 'flex items-center gap-0.5 text-amber-500');
      stars.append(svg(STAR_ICON, 'h-3 w-3'), el('span', 'text-slate-500', String(hotel.stars)));
      meta.appendChild(stars);
    }
    const distance = hotel.distance_km !== null && hotel.distance_km !== undefined
      ? ' · ' + hotel.distance_km + ' km' : '';
    const price = el('span', '', priceText(hotel, code) + distance);
    price.title = 'Estimated from the hotel’s star rating, not a live price.'; // hover tooltip
    meta.appendChild(price);
    return meta;
  }

  // ---------------------------------------------------------------------------
  // LIST <-> MAP LINK: highlighting one hotel
  // ---------------------------------------------------------------------------

  // Highlights the row(s) of one hotel in both lists and optionally scrolls to it.
  function setActive(id, scrollToIt) {
    activeId = id;
    const rows = document.querySelectorAll('#hotels-list li, #saved-hotels-list li');
    let first = null;
    rows.forEach((row) => {
      const isActive = row.dataset.hotelId === id;
      row.classList.toggle(ACTIVE_CLASS, isActive);
      if (isActive && !first) first = row;
    });
    if (scrollToIt && first) first.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  // Called by map.js when the user clicks a hotel marker.
  function onMarkerClick(id) {
    setActive(id, true);
  }

  // ---------------------------------------------------------------------------
  // SEARCH LIST ("Hotels near this place")
  // ---------------------------------------------------------------------------

  function makeSaveButton(hotel) {
    const button = el('button', 'flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold');
    button.type = 'button';
    if (findSaved(hotel)) {
      button.className += ' bg-emerald-50 text-emerald-700';
      button.disabled = true;
      button.append(svg(CHECK_ICON, 'h-3.5 w-3.5'), 'Saved');
    } else {
      button.className += ' bg-violet-50 text-violet-700 hover:bg-violet-100';
      button.append(svg(PLUS_ICON, 'h-3.5 w-3.5'), 'Save');
      button.addEventListener('click', () => saveHotel(hotel, button));
    }
    return button;
  }

  // The hotels to SHOW: allHotels, minus the ones the star filter hides, in the chosen order.
  function visibleHotels() {
    const shown = allHotels.filter((h) => minStars === 0 || (h.stars && h.stars >= minStars));
    const byDistance = (a, b) => a.distance_km - b.distance_km;
    if (sortBy === 'price') shown.sort((a, b) => a.price_per_night - b.price_per_night || byDistance(a, b));
    else if (sortBy === 'stars') shown.sort((a, b) => (b.stars || 0) - (a.stars || 0) || byDistance(a, b));
    else shown.sort(byDistance);
    return shown;
  }

  // Redraws the list AND the map markers from allHotels + the current sort/filter.
  // fitToView = true zooms the map to the markers (only for a brand-new search).
  function render(fitToView) {
    const shown = visibleHotels();
    list.replaceChildren();

    // The sort/filter row only appears when there is something to sort.
    controls.classList.toggle('hidden', allHotels.length < 2);
    if (allHotels.length === 0) {
      countLine.textContent = '';
    } else if (shown.length === 0) {
      countLine.textContent = 'No hotels match this rating filter.';
    } else {
      const unrated = allHotels.some((h) => !h.stars);
      countLine.textContent = 'Showing ' + shown.length + ' of ' + allHotels.length +
        (minStars > 0 && unrated ? ' (hotels without a star rating are hidden)' : '');
    }

    shown.forEach((hotel) => {
      const row = el('li', ROW_CLASSES + (hotel.id === activeId ? ' ' + ACTIVE_CLASS : ''));
      row.dataset.hotelId = hotel.id; // lets setActive() find this row

      // Clicking the name moves the map to the hotel and opens its popup.
      const info = el('button', 'min-w-0 flex-1 text-left');
      info.type = 'button';
      info.appendChild(el('div', 'truncate text-sm font-semibold', hotel.name));
      info.appendChild(makeMeta(hotel, currency));
      info.addEventListener('click', () => { TripMap.focusHotel(hotel.id); setActive(hotel.id, false); });

      // Right side: Save button on top, website button below.
      const actions = el('div', 'flex flex-none flex-col gap-1.5');
      actions.append(makeSaveButton(hotel), makeLinkButton(hotel));
      row.append(info, actions);
      list.appendChild(row);
    });

    // Markers always match what the list shows.
    TripMap.setHotels(shown, (hotel) => buildPopup(hotel, currency), fitToView, onMarkerClick);
  }

  // The sort and filter menus.
  sortSelect.addEventListener('change', () => { sortBy = sortSelect.value; render(false); });
  starsSelect.addEventListener('change', () => { minStars = Number(starsSelect.value); render(false); });

  // Writes the "How are prices estimated?" text using OUR price table in the trip's currency.
  // `estimates` comes from the server (hotels.py) already converted, so the page never shows
  // dollar amounts to someone whose trip is in another currency.
  function renderInfo(estimates, code) {
    if (!estimates || !infoText) return; // nothing to do without data or the text box
    const money = (amount) => formatMoney(amount, code);
    const stars = ['1', '2', '3', '4', '5'].map((n) => n + '\u2605 ' + money(estimates.stars[n])).join(', ');
    const kinds = estimates.kinds;
    infoText.textContent =
      'OpenStreetMap has no real hotel prices, so we estimate one room for one night from the star rating: ' +
      stars + '. With no rating we use the type (hostel ' + money(kinds.hostel) +
      ', guest house ' + money(kinds.guest_house) + ', motel ' + money(kinds.motel) +
      ', hotel ' + money(kinds.hotel) + '). Prices are in ' + code +
      (code === 'USD' ? '' : ', converted from US dollars at today\u2019s exchange rate') +
      '. Your hotel budget is 40% of the trip budget, divided by the nights and the rooms ' +
      '(2 travelers per room). These are not live quotes.';
  }

  function showMessage(text, isError) {
    messageBox.replaceChildren();
    messageBox.textContent = text || '';
    messageBox.className = 'mt-2 text-sm ' + (isError ? 'text-red-600' : 'text-slate-500');
  }

  // The loading state: a spinning circle with text, plus grey "skeleton" rows
  // that pulse where the hotels will appear.
  function showLoading(text) {
    messageBox.replaceChildren(svg(SPINNER_ICON, 'h-4 w-4 animate-spin'), text);
    messageBox.className = 'mt-2 flex items-center gap-2 text-sm text-slate-500';
    list.replaceChildren();
    for (let i = 0; i < 3; i++) {
      const row = el('li', 'flex animate-pulse items-center justify-between gap-3 border-t border-slate-100 py-3');
      const lines = el('div', 'flex-1 space-y-2');
      lines.append(el('div', 'h-3 w-2/3 rounded bg-slate-200'), el('div', 'h-3 w-1/2 rounded bg-slate-100'));
      row.append(lines, el('div', 'h-8 w-20 rounded-lg bg-slate-200'));
      list.appendChild(row);
    }
  }

  // =================== PUBLIC FUNCTION: load(place) ===================
  // Find hotels around place.latitude / place.longitude (called by destinations.js).
  async function load(place) {
    const myRequest = ++latestRequest;
    section.classList.remove('hidden'); // the section stays hidden until the first search
    allHotels = [];
    activeId = null;
    controls.classList.add('hidden');
    countLine.textContent = '';
    subtitle.textContent = '';
    TripMap.clearHotels();
    showLoading('Finding hotels near ' + place.name + '… this can take a few seconds.');

    // Build the address: /api/destinations/hotels/?lat=35.68&lon=139.69&trip=3
    let url = '/api/destinations/hotels/?lat=' + encodeURIComponent(place.latitude) +
              '&lon=' + encodeURIComponent(place.longitude);
    if (TRIP_ID) url += '&trip=' + encodeURIComponent(TRIP_ID);

    try {
      const data = await api(url);
      if (myRequest !== latestRequest) return; // a newer search has started: ignore this answer
      list.replaceChildren();                  // remove the loading skeleton
      renderInfo(data.estimates, data.currency); // the explanation box, in the trip's currency

      // Explain the budget rule in one line (only when a trip budget was used).
      if (data.budget) {
        subtitle.textContent = 'Up to ' + formatMoney(data.budget.per_night, data.budget.currency) +
          ' per room per night (' + data.budget.share_percent + '% of your trip budget, ' +
          data.budget.nights + ' night' + (data.budget.nights === 1 ? '' : 's') + ').';
      }

      if (data.hotels.length > 0) {
        showMessage(data.notice, false); // e.g. "This trip has no budget yet..." (empty otherwise)
        allHotels = data.hotels;
        currency = data.currency;
        render(true);
      } else if (data.budget && data.total_found > 0) {
        // Hotels exist but none fit the budget: say so and show nothing else.
        showMessage('No hotels within your budget.', false);
      } else {
        showMessage('No hotels found near ' + place.name + '.', false);
      }
    } catch (error) {
      if (myRequest !== latestRequest) return;
      list.replaceChildren();
      showMessage(error.message, true);
    }
  }

  // ---------------------------------------------------------------------------
  // SAVED HOTELS (PostgreSQL)
  // ---------------------------------------------------------------------------

  function renderSaved() {
    savedList.replaceChildren();
    savedCount.textContent = saved.length + ' saved';
    if (saved.length === 0) {
      savedList.appendChild(el('li', 'text-sm text-slate-500', 'No saved hotels yet. Press Save on a hotel above.'));
    }
    saved.forEach((row) => {
      const hotel = toView(row);
      const item = el('li', '-mx-2 flex items-start justify-between gap-2 rounded-lg border-t border-slate-100 px-2 py-3' +
        (hotel.id === activeId ? ' ' + ACTIVE_CLASS : ''));
      item.dataset.hotelId = hotel.id;

      // The name gets all the free space. It wraps onto a second line instead of
      // being cut off, so the full hotel name is always readable.
      const info = el('button', 'min-w-0 flex-1 text-left');
      info.type = 'button';
      info.appendChild(el('div', 'break-words text-sm font-semibold', hotel.name));
      info.appendChild(makeMeta(hotel, hotel.currency));
      info.addEventListener('click', () => { TripMap.focusHotel(hotel.id); setActive(hotel.id, false); });

      const remove = el('button', 'flex h-8 w-8 flex-none items-center justify-center rounded-lg text-red-600 hover:bg-red-50');
      remove.type = 'button';
      remove.setAttribute('aria-label', 'Remove ' + hotel.name);
      remove.appendChild(svg(TRASH_ICON, 'h-4 w-4'));
      remove.addEventListener('click', () => deleteSaved(row));

      // Buttons sit in a narrow column on the right: short link button above, bin below.
      const actions = el('div', 'flex flex-none flex-col items-end gap-1');
      actions.append(makeLinkButton(hotel, '', true), remove);
      item.append(info, actions);
      savedList.appendChild(item);
    });
    // Amber star markers for every saved hotel.
    TripMap.setSavedHotels(saved.map(toView), (hotel) => buildPopup(hotel, hotel.currency), onMarkerClick);
  }

  async function loadSaved() {
    const data = await api(TRIP_ID ? SAVED_API + '?trip=' + encodeURIComponent(TRIP_ID) : SAVED_API);
    saved = Array.isArray(data) ? data : data.results; // handles DRF pagination if it is ever turned on
    renderSaved();
    if (allHotels.length > 0) render(false); // refresh the Save / Saved buttons of the search list
  }

  // Save one hotel: POST it to Django, which stores it in PostgreSQL.
  async function saveHotel(hotel, button) {
    savedMessage.textContent = '';
    button.disabled = true;
    try {
      await api(SAVED_API, {
        method: 'POST',
        body: JSON.stringify({
          osm_id: hotel.id,
          name: hotel.name.slice(0, 200),
          stars: hotel.stars,
          address: (hotel.address || '').slice(0, 255),
          // Very long addresses would be rejected by the database column, so drop them.
          website: hotel.website && hotel.website.length <= 1000 ? hotel.website : '',
          maps_url: hotel.maps_url.length <= 1000 ? hotel.maps_url : '',
          latitude: hotel.latitude,
          longitude: hotel.longitude,
          price_per_night: hotel.price_per_night,
          currency: currency,
          trip: TRIP_ID ? Number(TRIP_ID) : null, // attach to the trip when we came from one
        }),
      });
      await loadSaved();
    } catch (error) {
      button.disabled = false;
      savedMessage.textContent = error.message;
    }
  }

  async function deleteSaved(row) {
    if (!confirm('Remove ' + row.name + ' from your saved hotels?')) return;
    savedMessage.textContent = '';
    try {
      await api(SAVED_API + row.id + '/', { method: 'DELETE' });
      await loadSaved();
    } catch (error) {
      savedMessage.textContent = error.message;
    }
  }

  // init(): called once by destinations.js when the page opens (after TripMap.init()).
  function init() {
    loadSaved().catch((error) => { savedMessage.textContent = error.message; });
  }

  return { load, init };
})();