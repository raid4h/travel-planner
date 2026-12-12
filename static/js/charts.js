(function () {
  const root = document.getElementById("dashboard-root");
  if (!root) return;

  const dataScript = document.getElementById("dashboard-chart-data");
  let chartPayload = {};
  if (dataScript) {
    try {
      chartPayload = JSON.parse(dataScript.textContent) || {};
    } catch (_) {
      chartPayload = {};
    }
  }

  let currentCurrency = "USD";
  let bdtRate = parseFloat(root.dataset.bdtRate || "122") || 122;

  const barCanvas = document.getElementById("tripBudgetBarChart");
  const barEmpty = document.getElementById("bar-chart-empty");
  const barTitleLabel = document.getElementById("barChartTitleLabel");
  const doughnutCanvas = document.getElementById("categoryDoughnutChart");
  const doughnutEmpty = document.getElementById("doughnut-chart-empty");

  const scopeFilter = document.getElementById("dashboard-scope-filter");
  const chartTripFilter = document.getElementById("chart-trip-filter");
  const usdBtn = document.getElementById("currUSD");
  const bdtBtn = document.getElementById("currBDT");

  const plannedCodeEl = document.getElementById("plannedCurrencyCode");
  const plannedValEl = document.getElementById("plannedBudgetMetric");
  const spentCodeEl = document.getElementById("spentCurrencyCode");
  const spentValEl = document.getElementById("spentBudgetMetric");
  const spentCapPill = document.getElementById("spentCapPill");
  const spentBar = document.getElementById("spentProgressBar");
  const remCodeEl = document.getElementById("remainingCurrencyCode");
  const remValEl = document.getElementById("remainingBudgetMetric");
  const remStatusPill = document.getElementById("remainingStatusPill");
  const remSubNote = document.getElementById("remainingSubNote");
  const activeCountEl = document.getElementById("kpiActiveCount");
  const statusPillEl = document.getElementById("kpiStatusPill");
  const breakdownEl = document.getElementById("kpiTripBreakdown");

  let barChart = null;
  let doughnutChart = null;

  function scaleValues(values) {
    if (!Array.isArray(values)) return [];
    const mult = currentCurrency === "BDT" ? bdtRate : 1;
    return values.map(function (v) {
      return Math.round((Number(v) || 0) * mult * 100) / 100;
    });
  }

  function formatMoneyString(rawStr) {
    const num = Number(rawStr);
    if (!Number.isFinite(num)) return String(rawStr || "0.00");
    return num.toFixed(2);
  }

  function renderBarChart(tripChart) {
    if (!barCanvas || typeof Chart === "undefined") return;
    if (barTitleLabel) {
      barTitleLabel.textContent =
        "Budget vs. Actual Spent (" + currentCurrency + ")";
    }

    if (!tripChart || !tripChart.has_data) {
      barCanvas.classList.add("hidden");
      if (barEmpty) barEmpty.classList.remove("hidden");
      return;
    }
    barCanvas.classList.remove("hidden");
    if (barEmpty) barEmpty.classList.add("hidden");

    const scaledBudgets = scaleValues(tripChart.budgets);
    const scaledSpent = scaleValues(tripChart.spent);
    const symbol = currentCurrency === "BDT" ? "BDT " : "$";

    if (barChart) {
      barChart.destroy();
    }
    barChart = new Chart(barCanvas, {
      type: "bar",
      data: {
        labels: tripChart.labels,
        datasets: [
          {
            label: "Planned Budget",
            data: scaledBudgets,
            backgroundColor: "#93c5fd",
            borderRadius: 6,
            borderSkipped: false,
          },
          {
            label: "Actual Spent",
            data: scaledSpent,
            backgroundColor: "#2563eb",
            borderRadius: 6,
            borderSkipped: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "top",
            labels: {
              boxWidth: 12,
              font: { size: 11, family: "Inter" },
            },
          },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                const val = Number(ctx.parsed.y || 0).toLocaleString(undefined, {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                });
                return " " + ctx.dataset.label + ": " + symbol + val;
              },
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            grid: { color: "#f1f5f9" },
            ticks: { font: { size: 10 } },
          },
          x: {
            grid: { display: false },
            ticks: { font: { size: 10 } },
          },
        },
      },
    });
  }

  function renderDoughnutChart(catChart) {
    if (!doughnutCanvas || typeof Chart === "undefined") return;
    if (!catChart || !catChart.has_data) {
      doughnutCanvas.classList.add("hidden");
      if (doughnutEmpty) doughnutEmpty.classList.remove("hidden");
      return;
    }
    doughnutCanvas.classList.remove("hidden");
    if (doughnutEmpty) doughnutEmpty.classList.add("hidden");

    const scaledCats = scaleValues(catChart.values);
    const symbol = currentCurrency === "BDT" ? "BDT " : "$";

    if (doughnutChart) {
      doughnutChart.destroy();
    }
    doughnutChart = new Chart(doughnutCanvas, {
      type: "doughnut",
      data: {
        labels: catChart.labels,
        datasets: [
          {
            data: scaledCats,
            backgroundColor: catChart.colors,
            borderWidth: 2,
            borderColor: "#ffffff",
            hoverOffset: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        radius: "85%",
        cutout: "68%",
        layout: {
          padding: 4,
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                const val = Number(ctx.parsed || 0).toLocaleString(undefined, {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                });
                return " " + ctx.label + ": " + symbol + val;
              },
            },
          },
        },
      },
    });
  }

  function applyCurrencyDisplay() {
    const isBdt = currentCurrency === "BDT";
    if (usdBtn && bdtBtn) {
      if (isBdt) {
        bdtBtn.className =
          "px-3 py-1 rounded-md bg-white text-slate-900 shadow-sm transition";
        usdBtn.className =
          "px-3 py-1 rounded-md text-slate-600 hover:text-slate-900 transition";
      } else {
        usdBtn.className =
          "px-3 py-1 rounded-md bg-white text-slate-900 shadow-sm transition";
        bdtBtn.className =
          "px-3 py-1 rounded-md text-slate-600 hover:text-slate-900 transition";
      }
    }

    if (plannedCodeEl) plannedCodeEl.textContent = currentCurrency;
    if (spentCodeEl) spentCodeEl.textContent = currentCurrency;

    if (plannedValEl) {
      plannedValEl.textContent = formatMoneyString(
        isBdt ? plannedValEl.dataset.bdt : plannedValEl.dataset.usd
      );
    }
    if (spentValEl) {
      spentValEl.textContent = formatMoneyString(
        isBdt ? spentValEl.dataset.bdt : spentValEl.dataset.usd
      );
    }
    if (remValEl && remCodeEl) {
      const isOver = remValEl.dataset.over === "true";
      remCodeEl.textContent = (isOver ? "-" : "") + currentCurrency;
      remValEl.textContent = formatMoneyString(
        isBdt ? remValEl.dataset.bdt : remValEl.dataset.usd
      );
    }

    renderBarChart(chartPayload.trip_budget_chart);
    renderDoughnutChart(chartPayload.category_chart);
  }

  function updateKpiFromStats(stats) {
    if (!stats) return;
    if (stats.usd_to_bdt_rate) {
      bdtRate = Number(stats.usd_to_bdt_rate) || bdtRate;
    }

    const ongoing = Number(stats.ongoing_count || 0);
    const upcoming = Number(stats.upcoming_count || 0);
    const completed = Number(stats.completed_count || 0);

    if (activeCountEl) {
      activeCountEl.textContent = String(ongoing + upcoming);
    }
    if (statusPillEl) {
      if (ongoing > 0) {
        statusPillEl.textContent = "In Progress";
        statusPillEl.className =
          "text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-100";
      } else if (upcoming > 0) {
        statusPillEl.textContent = "Scheduled";
        statusPillEl.className =
          "text-[11px] font-semibold text-brand-700 bg-brand-50 px-2 py-0.5 rounded-full border border-brand-100";
      } else {
        statusPillEl.textContent = completed > 0 ? "Completed" : "Idle";
        statusPillEl.className =
          "text-[11px] font-semibold text-slate-600 bg-slate-100 px-2 py-0.5 rounded-full";
      }
    }
    if (breakdownEl) {
      breakdownEl.innerHTML = "";
      const boldSpan = document.createElement("span");
      boldSpan.className = "font-semibold text-slate-700";
      boldSpan.textContent = ongoing + " ongoing";
      breakdownEl.appendChild(boldSpan);
      breakdownEl.appendChild(
        document.createTextNode(
          " \u2022 " + upcoming + " upcoming \u2022 " + completed + " completed"
        )
      );
    }

    if (plannedValEl) {
      plannedValEl.dataset.usd = stats.total_budget;
      plannedValEl.dataset.bdt = stats.total_budget_bdt;
    }
    if (spentValEl) {
      spentValEl.dataset.usd = stats.total_spent;
      spentValEl.dataset.bdt = stats.total_spent_bdt;
    }
    if (spentCapPill && stats.spent_percent !== undefined) {
      spentCapPill.textContent = stats.spent_percent + "% cap";
      spentCapPill.className = stats.is_over_budget
        ? "text-[11px] font-semibold px-2 py-0.5 rounded-full shrink-0 border bg-red-50 text-red-700 border-red-100"
        : "text-[11px] font-semibold px-2 py-0.5 rounded-full shrink-0 border bg-brand-50 text-brand-700 border-brand-100";
    }
    if (spentBar && stats.spent_bar_width !== undefined) {
      spentBar.style.width = stats.spent_bar_width + "%";
      spentBar.className =
        "h-1.5 rounded-full transition-all " +
        (stats.is_over_budget ? "bg-red-500" : "bg-brand-600");
    }

    if (remValEl && remCodeEl) {
      const isOver = Boolean(stats.is_over_budget);
      remValEl.dataset.over = isOver ? "true" : "false";
      remValEl.dataset.usd = stats.total_remaining_abs || stats.total_remaining;
      remValEl.dataset.bdt =
        stats.total_remaining_bdt_abs || stats.total_remaining_bdt;

      remCodeEl.className =
        "text-xs font-semibold tracking-wide " +
        (isOver ? "text-red-500" : "text-emerald-600");
      remValEl.className =
        "text-xl font-bold " +
        (isOver ? "text-red-600" : "text-emerald-600");

      if (remStatusPill) {
        const remNum = Number(stats.total_remaining || 0);
        const budNum = Number(stats.total_budget || 0);
        if (isOver) {
          remStatusPill.textContent = "Over Budget";
          remStatusPill.className =
            "text-[11px] font-semibold px-2 py-0.5 rounded-full bg-red-50 text-red-700 shrink-0";
        } else if (remNum === 0 && budNum > 0) {
          remStatusPill.textContent = "Balanced";
          remStatusPill.className =
            "text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 shrink-0";
        } else {
          remStatusPill.textContent = "On Track";
          remStatusPill.className =
            "text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 shrink-0";
        }
      }
      if (remSubNote) {
        remSubNote.textContent = isOver
          ? "Over overall planned budget"
          : "Available across active plans";
        remSubNote.className =
          "text-xs mt-2 truncate " +
          (isOver ? "text-red-500" : "text-slate-500");
      }
    }

    applyCurrencyDisplay();
  }

  function highlightFocusedTripCards(selectedTripId) {
    const cards = document.querySelectorAll("[data-trip-card-id]");
    cards.forEach(function (card) {
      if (!selectedTripId) {
        card.classList.remove("opacity-45", "ring-2", "ring-brand-500");
      } else if (String(card.dataset.tripCardId) === String(selectedTripId)) {
        card.classList.remove("opacity-45");
        card.classList.add("ring-2", "ring-brand-500");
        if (
          card.parentElement &&
          (card.parentElement.id === "upcomingTripsCarousel" ||
            card.parentElement.id === "ongoingTripsCarousel")
        ) {
          card.scrollIntoView({
            behavior: "smooth",
            block: "nearest",
            inline: "nearest",
          });
        }
      } else {
        card.classList.remove("ring-2", "ring-brand-500");
        card.classList.add("opacity-45");
      }
    });

    const expenseRows = document.querySelectorAll("[data-expense-trip-id]");
    expenseRows.forEach(function (row) {
      if (
        !selectedTripId ||
        String(row.dataset.expenseTripId) === String(selectedTripId)
      ) {
        row.classList.remove("hidden");
      } else {
        row.classList.add("hidden");
      }
    });
  }

  async function fetchScopedStats(selectedTripId, updateKpis) {
    if (!root.dataset.statsUrl) return;
    const url = selectedTripId
      ? root.dataset.statsUrl + "?trip=" + encodeURIComponent(selectedTripId)
      : root.dataset.statsUrl;
    try {
      const resp = await fetch(url);
      if (!resp.ok) return;
      const payload = await resp.json();
      if (payload.charts) {
        chartPayload = payload.charts;
      }
      if (updateKpis && payload.stats) {
        updateKpiFromStats(payload.stats);
      } else {
        renderBarChart(chartPayload.trip_budget_chart);
        renderDoughnutChart(chartPayload.category_chart);
      }
    } catch (_) {
      // Ignore transient network errors on filter switch
    }
  }

  renderBarChart(chartPayload.trip_budget_chart);
  renderDoughnutChart(chartPayload.category_chart);

  if (usdBtn) {
    usdBtn.addEventListener("click", function () {
      currentCurrency = "USD";
      applyCurrencyDisplay();
    });
  }
  if (bdtBtn) {
    bdtBtn.addEventListener("click", function () {
      currentCurrency = "BDT";
      applyCurrencyDisplay();
    });
  }

  if (scopeFilter) {
    scopeFilter.addEventListener("change", function () {
      const val = scopeFilter.value;
      if (chartTripFilter) {
        chartTripFilter.value = val;
      }
      highlightFocusedTripCards(val);
      fetchScopedStats(val, true);
    });
  }

  if (chartTripFilter) {
    chartTripFilter.addEventListener("change", function () {
      fetchScopedStats(chartTripFilter.value, false);
    });
  }

  // Collapsible Completed Trips Archive accordion
  const archiveToggleBtn = document.getElementById("completedTripsToggle");
  const archiveBody = document.getElementById("completedTripsBody");
  const archiveIcon = document.getElementById("archiveToggleIcon");
  if (archiveToggleBtn && archiveBody) {
    archiveToggleBtn.addEventListener("click", function () {
      const isHidden = archiveBody.classList.toggle("hidden");
      archiveToggleBtn.setAttribute("aria-expanded", String(!isHidden));
      if (archiveIcon) {
        archiveIcon.classList.toggle("rotate-180", isHidden);
      }
    });
  }

  // Reusable horizontal trip carousel binder (supports both Current Trips and Upcoming Trips)
  function bindTripCarousel(trackId, prevId, nextId, counterId) {
    const track = document.getElementById(trackId);
    const prevBtn = document.getElementById(prevId);
    const nextBtn = document.getElementById(nextId);
    const counterEl = counterId ? document.getElementById(counterId) : null;
    if (!track) return;

    const cards = track.querySelectorAll("[data-trip-card-id]");
    const totalCards = cards.length;
    if (!totalCards) return;

    function getStep() {
      const firstCard = cards[0];
      return firstCard ? firstCard.getBoundingClientRect().width + 16 : 320;
    }

    function syncState() {
      const maxScroll = Math.max(0, track.scrollWidth - track.clientWidth);
      if (prevBtn) {
        prevBtn.disabled = track.scrollLeft <= 2;
      }
      if (nextBtn) {
        nextBtn.disabled = track.scrollLeft >= maxScroll - 2;
      }
      if (counterEl && totalCards > 1) {
        const step = getStep();
        const currentIdx = Math.min(
          totalCards,
          Math.max(1, Math.round(track.scrollLeft / step) + 1)
        );
        counterEl.textContent = currentIdx + " / " + totalCards;
      }
    }

    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        track.scrollBy({ left: -getStep(), behavior: "smooth" });
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        track.scrollBy({ left: getStep(), behavior: "smooth" });
      });
    }
    track.addEventListener("scroll", syncState, { passive: true });
    window.addEventListener("resize", syncState);
    syncState();
  }

  bindTripCarousel(
    "ongoingTripsCarousel",
    "ongoingCarouselPrev",
    "ongoingCarouselNext",
    "ongoingCarouselCounter"
  );
  bindTripCarousel(
    "upcomingTripsCarousel",
    "upcomingCarouselPrev",
    "upcomingCarouselNext",
    "upcomingCarouselCounter"
  );
})();

// Redesigned Live Destination Weather Widget (talks to /api/destinations/<id>/weather/)
(function () {
  const destDataEl = document.getElementById("dashboard-destinations-data");
  const selectEl = document.getElementById("dashboard-weather-select");
  const locEl = document.getElementById("dashboard-weather-loc");
  const tempEl = document.getElementById("dashboard-weather-temp");
  const condEl = document.getElementById("dashboard-weather-cond");
  const metaEl = document.getElementById("dashboard-weather-meta");
  const heroIconEl = document.getElementById("dashboard-weather-hero-icon");
  const msgEl = document.getElementById("dashboard-weather-msg");
  const rowEl = document.getElementById("dashboard-weather-row");

  if (!destDataEl || !rowEl) return;

  let destinations = [];
  try {
    destinations = JSON.parse(destDataEl.textContent) || [];
  } catch (_) {
    return;
  }
  if (!destinations.length) return;

  let latestRequest = 0;

  function pickWeatherStyle(condition) {
    const text = String(condition || "").toLowerCase();
    if (text.includes("thunder")) {
      return {
        fa: "fa-cloud-bolt",
        iconColor: "text-purple-600",
        heroFa: "fa-cloud-bolt",
        isWet: true,
      };
    }
    if (text.includes("snow")) {
      return {
        fa: "fa-snowflake",
        iconColor: "text-sky-500",
        heroFa: "fa-snowflake",
        isWet: true,
      };
    }
    if (
      text.includes("rain") ||
      text.includes("drizzle") ||
      text.includes("shower")
    ) {
      return {
        fa: "fa-cloud-rain",
        iconColor: "text-blue-600",
        heroFa: "fa-cloud-showers-heavy",
        isWet: true,
      };
    }
    if (text.includes("clear")) {
      return {
        fa: "fa-sun",
        iconColor: "text-amber-500",
        heroFa: "fa-sun",
        isWet: false,
      };
    }
    return {
      fa: "fa-cloud-sun",
      iconColor: "text-slate-400",
      heroFa: "fa-cloud-sun",
      isWet: false,
    };
  }

  function timeAgo(isoString) {
    if (!isoString) return "just now";
    const minutes = Math.round(
      (Date.now() - new Date(isoString).getTime()) / 60000
    );
    if (minutes < 1) return "just now";
    if (minutes < 60) return minutes + "m ago";
    if (minutes < 1440) return Math.round(minutes / 60) + "h ago";
    return Math.round(minutes / 1440) + "d ago";
  }

  function makeEl(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function buildDayMicroCard(day, isToday) {
    const date = new Date(day.forecast_date + "T00:00:00");
    const style = pickWeatherStyle(day.condition);
    const highRain =
      day.rain_probability !== null && Number(day.rain_probability) >= 50;

    let cardClasses =
      "flex-shrink-0 w-16 p-2 rounded-xl border text-center flex flex-col items-center ";
    if (isToday) {
      cardClasses += "bg-blue-50/80 border-blue-200/80";
    } else if (highRain) {
      cardClasses += "bg-purple-50/70 border-purple-200/60";
    } else {
      cardClasses += "bg-slate-50 border-slate-100";
    }

    const card = makeEl("div", cardClasses);
    card.appendChild(
      makeEl(
        "span",
        isToday
          ? "text-[11px] font-bold text-brand-700"
          : highRain
            ? "text-[11px] font-semibold text-purple-900"
            : "text-[11px] font-semibold text-slate-700",
        isToday
          ? "Today"
          : date.toLocaleDateString("en-US", { weekday: "short" })
      )
    );
    card.appendChild(
      makeEl(
        "span",
        "text-[10px] text-slate-400",
        date.toLocaleDateString("en-US", { month: "short", day: "numeric" })
      )
    );
    card.appendChild(
      makeEl("i", "fa-solid " + style.fa + " " + style.iconColor + " text-sm my-2")
    );
    card.appendChild(
      makeEl(
        "span",
        "text-xs font-bold text-slate-800",
        Math.round(day.temp_max) + "\u00b0"
      )
    );
    card.appendChild(
      makeEl(
        "span",
        "text-[10px] text-slate-500",
        Math.round(day.temp_min) + "\u00b0"
      )
    );

    const rainText =
      day.rain_probability === null ? "\u2013" : day.rain_probability + "%";
    const rainRow = makeEl(
      "span",
      highRain
        ? "text-[10px] text-purple-600 font-bold mt-1"
        : isToday
          ? "text-[10px] text-blue-500 font-semibold mt-1"
          : "text-[10px] text-slate-400 font-medium mt-1"
    );
    if (isToday || highRain) {
      const drop = makeEl("i", "fa-solid fa-droplet text-[8px] mr-0.5");
      rainRow.appendChild(drop);
    }
    rainRow.appendChild(document.createTextNode(rainText));
    card.appendChild(rainRow);

    card.title = day.condition || "";
    return card;
  }

  async function loadDestinationWeather(destId) {
    const chosen =
      destinations.find(function (d) {
        return String(d.id) === String(destId);
      }) || destinations[0];
    if (!chosen) return;

    const reqId = ++latestRequest;
    const locLabel = chosen.country
      ? chosen.name + ", " + chosen.country
      : chosen.name;

    if (locEl) locEl.textContent = locLabel;
    if (tempEl) tempEl.textContent = "--\u00b0C";
    if (condEl) condEl.textContent = "Loading\u2026";
    if (metaEl) metaEl.textContent = "Fetching 7-day forecast\u2026";
    rowEl.replaceChildren();
    if (msgEl) {
      msgEl.textContent = "Loading 7-day forecast\u2026";
      msgEl.classList.remove("hidden");
    }

    try {
      let days;
      if (typeof DestUtils !== "undefined" && DestUtils.api) {
        days = await DestUtils.api(
          "/api/destinations/" + chosen.id + "/weather/"
        );
      } else {
        const resp = await fetch(
          "/api/destinations/" + chosen.id + "/weather/"
        );
        if (!resp.ok) throw new Error("Weather service is unavailable.");
        days = await resp.json();
      }
      if (reqId !== latestRequest) return;

      if (!Array.isArray(days) || !days.length) {
        if (condEl) condEl.textContent = "Unavailable";
        if (msgEl) {
          msgEl.textContent = "No forecast available for this destination.";
          msgEl.classList.remove("hidden");
        }
        return;
      }

      if (msgEl) msgEl.classList.add("hidden");

      const today = days[0];
      const todayStyle = pickWeatherStyle(today.condition);
      if (tempEl) tempEl.textContent = Math.round(today.temp_max) + "\u00b0C";
      if (condEl) condEl.textContent = today.condition || "Forecast";
      if (heroIconEl) {
        heroIconEl.replaceChildren(
          makeEl("i", "fa-solid " + todayStyle.heroFa)
        );
      }

      const newestFetched = days
        .map(function (d) {
          return d.fetched_at;
        })
        .filter(Boolean)
        .sort()
        .pop();
      if (metaEl) {
        metaEl.textContent =
          "Updated " + timeAgo(newestFetched) + " \u2022 Next 7 days";
      }

      days.forEach(function (day, idx) {
        rowEl.appendChild(buildDayMicroCard(day, idx === 0));
      });
    } catch (err) {
      if (reqId !== latestRequest) return;
      if (condEl) condEl.textContent = "Offline";
      if (metaEl) metaEl.textContent = "Cached forecast unavailable";
      if (msgEl) {
        msgEl.textContent =
          (err && err.message) ||
          "Weather service is temporarily unavailable.";
        msgEl.classList.remove("hidden");
      }
    }
  }

  loadDestinationWeather(selectEl ? selectEl.value : destinations[0].id);

  if (selectEl) {
    selectEl.addEventListener("change", function () {
      loadDestinationWeather(selectEl.value);
    });
  }
})();
