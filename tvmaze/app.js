const API_BASE = "https://api.tvmaze.com";
const API_ROOT =
  new URLSearchParams(window.location.search).get("backend") === "python"
    ? "/api"
    : API_BASE;
const TOP_LIMIT = 100;
const CATALOG_DELAY_MS = 550;
const CACHE_KEY = "tvmaze-screen-guide-top100-v1";
const HIGH_RATING_THRESHOLD = 7;

const state = {
  rankedShows: [],
  nextCatalogPage: 0,
  scanComplete: false,
  scanController: null,
  searchShows: [],
  searchController: null,
  scheduleController: null,
  detailsController: null,
};

const topStatus = document.getElementById("top-status");
const topResults = document.getElementById("top-results");
const topGenre = document.getElementById("top-genre");
const topPlatform = document.getElementById("top-platform");
const scanButton = document.getElementById("scan-button");
const stopScanButton = document.getElementById("stop-scan-button");
const searchForm = document.getElementById("search-form");
const searchQuery = document.getElementById("search-query");
const searchGenre = document.getElementById("search-genre");
const searchStatus = document.getElementById("search-status");
const searchHighlights = document.getElementById("search-highlights");
const searchResults = document.getElementById("search-results");
const scheduleForm = document.getElementById("schedule-form");
const scheduleDate = document.getElementById("schedule-date");
const scheduleCountry = document.getElementById("schedule-country");
const scheduleStatus = document.getElementById("schedule-status");
const scheduleResults = document.getElementById("schedule-results");
const showDialog = document.getElementById("show-dialog");
const detailTitle = document.getElementById("detail-title");
const detailStatus = document.getElementById("detail-status");
const detailContent = document.getElementById("detail-content");

// Show an accessible status message and clear stale visual states.
function setStatus(element, message, stateName = "") {
  element.textContent = message;
  if (stateName) {
    element.dataset.state = stateName;
  } else {
    delete element.dataset.state;
  }
}

// Disable a submitted form and restore its button label when work finishes.
function setFormBusy(form, isBusy, busyLabel = "") {
  const button = form.querySelector('button[type="submit"]');
  if (isBusy) {
    if (!button.dataset.idleLabel) {
      button.dataset.idleLabel = button.textContent;
    }
    button.textContent = busyLabel;
  } else {
    button.textContent = button.dataset.idleLabel || button.textContent;
  }
  button.disabled = isBusy;
}

// Wait between catalog requests to stay below TVmaze's documented rate limit.
function wait(milliseconds) {
  return new Promise((resolve) => {
    // Let the browser resume the catalog scan after the rate-limit pause.
    window.setTimeout(resolve, milliseconds);
  });
}

// Fetch JSON from TVmaze and report HTTP or API failures clearly.
async function requestJson(url, signal, allowNotFound = false) {
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
    signal,
  });
  if (allowNotFound && response.status === 404) {
    return null;
  }
  if (response.status === 429) {
    throw new Error("TVmaze rate limit reached. Wait a moment, then resume.");
  }
  if (!response.ok) {
    throw new Error(`TVmaze returned HTTP ${response.status}.`);
  }
  return response.json();
}

// Return the numeric average rating, or null when the show is unrated.
function getRating(show) {
  const rating = show.rating && show.rating.average;
  return typeof rating === "number" && Number.isFinite(rating) ? rating : null;
}

// Return show genres as a safe, consistently shaped list.
function getGenres(show) {
  return Array.isArray(show.genres) ? show.genres : [];
}

// Keep the highest rated unique shows, using title as a stable tie-breaker.
function compareRatedShows(first, second) {
  return getRating(second) - getRating(first) || first.name.localeCompare(second.name);
}

// Merge newly fetched index records into the current top 100.
function mergeRatedShows(shows) {
  const uniqueShows = new Map();
  for (const show of state.rankedShows) {
    uniqueShows.set(show.id, show);
  }
  for (const show of shows) {
    if (show && show.id !== undefined && typeof show.name === "string" && getRating(show) !== null) {
      uniqueShows.set(show.id, show);
    }
  }
  state.rankedShows = Array.from(uniqueShows.values())
    .sort(compareRatedShows)
    .slice(0, TOP_LIMIT);
}

// Create a DOM element and insert supplied text without interpreting it as HTML.
function createElement(tagName, className = "", text = "") {
  const element = document.createElement(tagName);
  if (className) {
    element.className = className;
  }
  element.textContent = text;
  return element;
}

// Format the current TVmaze average for cards and details.
function formatRating(show) {
  const rating = getRating(show);
  return rating === null ? "Not rated" : `${rating.toFixed(1)} / 10`;
}

// Return the channel or platform name when TVmaze has one.
function getPlatformName(show) {
  const platform = show.network || show.webChannel;
  return platform && platform.name ? platform.name : "";
}

// Format a show's usual network-local airtime.
function formatAiring(show) {
  const schedule = show.schedule || {};
  const days = Array.isArray(schedule.days) ? schedule.days : [];
  const details = [];
  if (days.length) {
    details.push(days.join(", "));
  }
  if (schedule.time) {
    details.push(schedule.time);
  }
  return details.length ? `${details.join(" at ")} (local time)` : "Not listed";
}

// Format the typical episode duration when available.
function formatRuntime(show) {
  const minutes = show.averageRuntime || show.runtime;
  return typeof minutes === "number" && minutes > 0 ? `${minutes} min` : "Not listed";
}

// Format season, episode, date, and airtime details in one reusable label.
function formatEpisode(episode) {
  const details = [];
  if (episode.season != null && episode.number != null) {
    details.push(`S${String(episode.season).padStart(2, "0")}E${String(episode.number).padStart(2, "0")}`);
  }
  if (episode.name) {
    details.push(episode.name);
  }
  if (episode.airdate) {
    details.push(episode.airdate);
  }
  if (episode.airtime) {
    details.push(episode.airtime);
  }
  if (episode.runtime) {
    details.push(`${episode.runtime} min`);
  }
  return details.join(" · ") || "Episode timing not listed";
}

// Convert a TVmaze HTML summary to plain text before displaying it.
function getPlainSummary(summary) {
  if (!summary) {
    return "No summary is available.";
  }
  return new DOMParser().parseFromString(summary, "text/html").body.textContent.trim();
}

// Add a card for a show and optionally include its rank or schedule episode.
function createShowCard(show, rank = null, extra = "") {
  const card = createElement("article", "show-card");
  if (show.image && show.image.medium) {
    const poster = createElement("img", "poster");
    poster.src = show.image.medium;
    poster.alt = `Poster for ${show.name}`;
    poster.loading = "lazy";
    card.append(poster);
  }

  const content = createElement("div", "show-content");
  const heading = createElement("div", "show-heading");
  if (rank !== null) {
    heading.append(createElement("span", "rank", `#${rank}`));
  }
  heading.append(createElement("h3", "", show.name || "Untitled show"));
  content.append(heading);
  content.append(createElement("p", "show-rating", `TVmaze rating: ${formatRating(show)}`));

  const metadata = [getPlatformName(show), show.status, formatRuntime(show)]
    .filter(Boolean)
    .join(" · ");
  if (metadata) {
    content.append(createElement("p", "show-meta", metadata));
  }
  const genres = getGenres(show);
  if (genres.length) {
    content.append(createElement("p", "show-genres", genres.join(" · ")));
  }
  if (extra) {
    content.append(createElement("p", "show-extra", extra));
  } else {
    const airing = formatAiring(show);
    if (airing !== "Not listed") {
      content.append(createElement("p", "show-meta", `Airs ${airing}`));
    }
  }

  const detailsButton = createElement("button", "details-button", "Show details");
  detailsButton.type = "button";
  detailsButton.dataset.showId = String(show.id);
  content.append(detailsButton);
  card.append(content);
  return card;
}

// Render one shared card layout for ranking, search, and schedule results.
function renderShowCards(container, entries, emptyMessage) {
  container.replaceChildren();
  if (!entries.length) {
    container.append(createElement("p", "empty-state", emptyMessage));
    return;
  }
  for (const entry of entries) {
    container.append(createShowCard(entry.show, entry.rank, entry.extra));
  }
}

// Populate a genre or platform dropdown while preserving a valid selection.
function populateFilter(select, values, allLabel) {
  const previousValue = select.value;
  const uniqueValues = Array.from(new Set(values)).sort();
  select.replaceChildren();
  const allOption = createElement("option", "", allLabel);
  allOption.value = "";
  select.append(allOption);
  let canKeepPrevious = previousValue === "";
  for (const value of uniqueValues) {
    const option = createElement("option", "", value);
    option.value = value;
    select.append(option);
    if (value === previousValue) {
      canKeepPrevious = true;
    }
  }
  select.value = canKeepPrevious ? previousValue : "";
}

// Rebuild the top-list filters from the shows currently in the ranking.
function updateTopFilters() {
  const genres = [];
  const platforms = [];
  for (const show of state.rankedShows) {
    genres.push(...getGenres(show));
    const platform = getPlatformName(show);
    if (platform) {
      platforms.push(platform);
    }
  }
  populateFilter(topGenre, genres, "All genres");
  populateFilter(topPlatform, platforms, "All networks and platforms");
}

// Render the ranked list after applying the selected genre and platform.
function renderTopRated() {
  const entries = [];
  for (let index = 0; index < state.rankedShows.length; index += 1) {
    const show = state.rankedShows[index];
    if (topGenre.value && !getGenres(show).includes(topGenre.value)) {
      continue;
    }
    if (topPlatform.value && getPlatformName(show) !== topPlatform.value) {
      continue;
    }
    entries.push({ show, rank: index + 1, extra: "" });
  }
  renderShowCards(topResults, entries, "No rated shows match these filters yet.");
}

// Update the scan buttons to show whether the index is ready, active, or paused.
function updateScanControls() {
  scanButton.disabled = Boolean(state.scanController);
  stopScanButton.hidden = !state.scanController;
  scanButton.textContent = state.scanController
    ? "Scanning catalog…"
    : state.scanComplete
      ? "Refresh all-time Top 100"
      : state.nextCatalogPage
        ? "Resume catalog scan"
        : "Build all-time Top 100";
}

// Keep only the fields needed to render and open the cached top-rated cards.
function compactShow(show) {
  return {
    id: show.id,
    name: show.name,
    genres: show.genres,
    rating: show.rating,
    status: show.status,
    runtime: show.runtime,
    averageRuntime: show.averageRuntime,
    schedule: show.schedule,
    network: show.network,
    webChannel: show.webChannel,
    image: show.image,
  };
}

// Validate a cached show record before using it in the page.
function isRatedShow(show) {
  return Boolean(
    show &&
    (typeof show.id === "number" || typeof show.id === "string") &&
    typeof show.name === "string" &&
    getRating(show) !== null
  );
}

// Restore the last completed ranking from browser storage, if it is valid.
function restoreTopCache() {
  const saved = localStorage.getItem(CACHE_KEY);
  if (!saved) {
    return false;
  }
  const cache = JSON.parse(saved);
  if (cache.version !== 1 || !Array.isArray(cache.shows) || !cache.completedAt) {
    throw new Error("The saved ranking has an unsupported format.");
  }
  for (const show of cache.shows) {
    if (!isRatedShow(show)) {
      throw new Error("The saved ranking contains invalid show data.");
    }
  }
  state.rankedShows = cache.shows.slice(0, TOP_LIMIT);
  state.scanComplete = true;
  updateTopFilters();
  renderTopRated();
  setStatus(
    topStatus,
    `Loaded the saved ranking from ${new Date(cache.completedAt).toLocaleString()}. Refresh to update it.`
  );
  return true;
}

// Save the finished top list and return any browser-storage error for display.
function saveTopCache() {
  const cache = {
    version: 1,
    completedAt: new Date().toISOString(),
    shows: state.rankedShows.map(compactShow),
  };
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(cache));
    return "";
  } catch (error) {
    return error.message;
  }
}

// Scan TVmaze's ID-paginated index until it returns 404, ranking rated shows as pages arrive.
async function scanCatalog(signal) {
  while (true) {
    const page = state.nextCatalogPage;
    const shows = await requestJson(`${API_ROOT}/shows?page=${page}`, signal, true);
    if (shows === null) {
      state.scanComplete = true;
      const storageError = saveTopCache();
      updateTopFilters();
      renderTopRated();
      setStatus(
        topStatus,
        storageError
          ? `Catalog complete. Browser could not save the ranking: ${storageError}`
          : `Catalog complete: ranked ${state.rankedShows.length} rated shows and saved the list in this browser.`,
        storageError ? "warning" : ""
      );
      return;
    }
    if (!Array.isArray(shows)) {
      throw new Error(`TVmaze returned an invalid catalog page (${page}).`);
    }

    mergeRatedShows(shows);
    state.nextCatalogPage += 1;
    if (page === 0 || state.nextCatalogPage % 5 === 0) {
      updateTopFilters();
      renderTopRated();
      setStatus(
        topStatus,
        `Scanned ${state.nextCatalogPage} catalog pages; ${state.rankedShows.length} rated shows are currently ranked.`
      );
    }
    await wait(CATALOG_DELAY_MS);
  }
}

// Start, resume, or refresh the complete all-time ranking.
async function handleScanClick() {
  if (state.scanController) {
    return;
  }
  if (state.scanComplete) {
    state.rankedShows = [];
    state.nextCatalogPage = 0;
    state.scanComplete = false;
    updateTopFilters();
    renderTopRated();
  }

  state.scanController = new AbortController();
  const controller = state.scanController;
  updateScanControls();
  setStatus(topStatus, `Scanning TVmaze catalog from page ${state.nextCatalogPage}…`);
  try {
    await scanCatalog(controller.signal);
  } catch (error) {
    if (error.name === "AbortError") {
      setStatus(topStatus, `Paused after ${state.nextCatalogPage} pages. Select Resume to continue.`);
    } else {
      setStatus(topStatus, `Catalog scan stopped at page ${state.nextCatalogPage}: ${error.message}`, "error");
    }
  } finally {
    if (state.scanController === controller) {
      state.scanController = null;
      updateScanControls();
    }
  }
}

// Pause the active catalog scan without losing its current page or rankings.
function handleScanPause() {
  if (state.scanController) {
    state.scanController.abort();
  }
}

// Filter the current top list when a genre or platform changes.
function handleTopFilterChange() {
  renderTopRated();
}

// Switch the visible category and update the selected state of its tab.
function handleTabClick(event) {
  const selectedTab = event.currentTarget;
  for (const tab of document.querySelectorAll(".tab-button")) {
    const isSelected = tab === selectedTab;
    tab.setAttribute("aria-pressed", String(isSelected));
    document.getElementById(tab.dataset.panel).hidden = !isSelected;
  }
}

// Rebuild the search results using the selected genre filter.
function renderSearchResults() {
  const entries = [];
  const matchingShows = [];
  for (const show of state.searchShows) {
    if (!searchGenre.value || getGenres(show).includes(searchGenre.value)) {
      entries.push({ show, rank: null, extra: "" });
      matchingShows.push(show);
    }
  }
  renderShowCards(searchResults, entries, "No shows match this search and genre.");
  searchHighlights.replaceChildren();
  for (const message of getSearchHighlights(matchingShows)) {
    searchHighlights.append(createElement("li", "", message));
  }
  searchHighlights.hidden = !searchHighlights.childElementCount;
}

// Return one message for each category represented in the visible results.
function getSearchHighlights(shows) {
  const highlights = [];
  if (
    shows.some((show) =>
      getGenres(show).some(
        (genre) => typeof genre === "string" && genre.toLowerCase() === "drama"
      )
    )
  ) {
    highlights.push("Drama match found");
  }
  if (
    shows.some((show) => {
      const rating = getRating(show);
      return rating !== null && rating >= HIGH_RATING_THRESHOLD;
    })
  ) {
    highlights.push("High rated show found");
  }
  if (
    shows.some(
      (show) =>
        typeof show.language === "string" &&
        show.language.toLowerCase() === "english"
    )
  ) {
    highlights.push("English show found");
  }
  return highlights;
}

// Search TVmaze by title/name keyword and display the returned matches.
async function handleSearchSubmit(event) {
  event.preventDefault();
  searchHighlights.replaceChildren();
  searchHighlights.hidden = true;
  const query = searchQuery.value.trim();
  if (!query) {
    setStatus(searchStatus, "Enter a title/name keyword to search.", "warning");
    return;
  }
  if (state.searchController) {
    state.searchController.abort();
  }

  const controller = new AbortController();
  state.searchController = controller;
  setFormBusy(searchForm, true, "Searching…");
  setStatus(searchStatus, "Searching TVmaze…");
  try {
    const results = await requestJson(
      `${API_ROOT}/search/shows?q=${encodeURIComponent(query)}`,
      controller.signal
    );
    if (!Array.isArray(results)) {
      throw new Error("TVmaze returned an invalid search response.");
    }
    state.searchShows = [];
    for (const result of results) {
      if (result.show) {
        state.searchShows.push(result.show);
      }
    }
    const genres = [];
    for (const show of state.searchShows) {
      genres.push(...getGenres(show));
    }
    populateFilter(searchGenre, genres, "All genres");
    renderSearchResults();
    setStatus(searchStatus, `${state.searchShows.length} matching shows found.`);
  } catch (error) {
    if (error.name !== "AbortError") {
      setStatus(searchStatus, `Search failed: ${error.message}`, "error");
    }
  } finally {
    if (state.searchController === controller) {
      state.searchController = null;
      setFormBusy(searchForm, false);
    }
  }
}

// Apply a genre choice to the current search results.
function handleSearchGenreChange() {
  renderSearchResults();
}

// Convert a scheduled episode into a card entry with its airing information.
function createScheduleEntry(episode) {
  return {
    show: episode.show,
    rank: null,
    extra: formatEpisode(episode),
  };
}

// Fetch and render episodes for the chosen country and date.
async function handleScheduleSubmit(event) {
  event.preventDefault();
  if (state.scheduleController) {
    state.scheduleController.abort();
  }

  const controller = new AbortController();
  state.scheduleController = controller;
  setFormBusy(scheduleForm, true, "Loading…");
  setStatus(scheduleStatus, "Loading the TVmaze schedule…");
  const query = new URLSearchParams({
    country: scheduleCountry.value,
    date: scheduleDate.value,
  });
  try {
    const episodes = await requestJson(`${API_ROOT}/schedule?${query}`, controller.signal);
    if (!Array.isArray(episodes)) {
      throw new Error("TVmaze returned an invalid schedule.");
    }
    const entries = [];
    for (const episode of episodes) {
      if (episode.show) {
        entries.push(createScheduleEntry(episode));
      }
    }
    renderShowCards(scheduleResults, entries, "No episodes are listed for this date.");
    setStatus(scheduleStatus, `${entries.length} episodes listed for ${scheduleDate.value}.`);
  } catch (error) {
    if (error.name !== "AbortError") {
      setStatus(scheduleStatus, `Schedule lookup failed: ${error.message}`, "error");
    }
  } finally {
    if (state.scheduleController === controller) {
      state.scheduleController = null;
      setFormBusy(scheduleForm, false);
    }
  }
}

// Add a labeled fact to the show-details definition list.
function addDetailRow(list, label, value) {
  list.append(createElement("dt", "", label), createElement("dd", "", value));
}

// Render show metadata, the next listed episode, and a plain-text summary.
function renderShowDetails(show) {
  detailTitle.textContent = show.name || "Show details";
  detailContent.replaceChildren();
  const list = createElement("dl", "detail-list");
  const embedded = show._embedded || {};
  const nextEpisode = embedded.nextepisode;
  const facts = [
    ["TVmaze rating", formatRating(show)],
    ["Genres", getGenres(show).join(", ") || "Not listed"],
    ["Status", show.status || "Not listed"],
    ["Premiered", show.premiered || "Not listed"],
    ["Network or platform", getPlatformName(show) || "Not listed"],
    ["Usual airtime", formatAiring(show)],
    ["Typical episode length", formatRuntime(show)],
    ["Next episode", nextEpisode ? formatEpisode(nextEpisode) : "Not listed"],
  ];
  for (const fact of facts) {
    addDetailRow(list, fact[0], fact[1]);
  }
  detailContent.append(list);
  detailContent.append(createElement("h3", "", "About the show"));
  detailContent.append(createElement("p", "summary", getPlainSummary(show.summary)));
  const sourceLink = createElement("a", "", "Open this show on TVmaze");
  sourceLink.href = `https://www.tvmaze.com/shows/${encodeURIComponent(show.id)}`;
  sourceLink.target = "_blank";
  sourceLink.rel = "noopener noreferrer";
  detailContent.append(sourceLink);
  setStatus(detailStatus, "");
}

// Open the detail dialog and fetch its current TVmaze record with next episode.
async function openShowDetails(showId) {
  if (state.detailsController) {
    state.detailsController.abort();
  }
  const controller = new AbortController();
  state.detailsController = controller;
  detailTitle.textContent = "Loading show details";
  detailContent.replaceChildren();
  setStatus(detailStatus, "Loading details from TVmaze…");
  if (!showDialog.open) {
    showDialog.showModal();
  }
  try {
    const show = await requestJson(
      `${API_ROOT}/shows/${encodeURIComponent(showId)}?embed=nextepisode`,
      controller.signal
    );
    if (!show || typeof show.name !== "string") {
      throw new Error("TVmaze returned invalid show details.");
    }
    renderShowDetails(show);
  } catch (error) {
    if (error.name !== "AbortError") {
      setStatus(detailStatus, `Could not load show details: ${error.message}`, "error");
    }
  } finally {
    if (state.detailsController === controller) {
      state.detailsController = null;
    }
  }
}

// Open details for the card button clicked in any results list.
function handleShowCardClick(event) {
  const button = event.target.closest("[data-show-id]");
  if (button && event.currentTarget.contains(button)) {
    openShowDetails(button.dataset.showId);
  }
}

// Stop an in-flight details request when the dialog is closed.
function handleDialogClose() {
  if (state.detailsController) {
    state.detailsController.abort();
    state.detailsController = null;
  }
}

// Set the date input to today in the visitor's local calendar.
function setScheduleDateToToday() {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");
  scheduleDate.value = `${today.getFullYear()}-${month}-${day}`;
}

// Connect handlers, restore a cached ranking, and prepare the schedule form.
function initializeApp() {
  for (const tab of document.querySelectorAll(".tab-button")) {
    tab.addEventListener("click", handleTabClick);
  }
  for (const results of [topResults, searchResults, scheduleResults]) {
    results.addEventListener("click", handleShowCardClick);
  }
  topGenre.addEventListener("change", handleTopFilterChange);
  topPlatform.addEventListener("change", handleTopFilterChange);
  scanButton.addEventListener("click", handleScanClick);
  stopScanButton.addEventListener("click", handleScanPause);
  searchForm.addEventListener("submit", handleSearchSubmit);
  searchGenre.addEventListener("change", handleSearchGenreChange);
  scheduleForm.addEventListener("submit", handleScheduleSubmit);
  showDialog.addEventListener("close", handleDialogClose);
  setScheduleDateToToday();
  updateScanControls();

  try {
    if (!restoreTopCache()) {
      setStatus(topStatus, "Start a full catalog scan to build the all-time top 100.");
    }
  } catch (error) {
    setStatus(topStatus, `Could not read the saved ranking: ${error.message}. Build a new one.`, "warning");
  }
}

initializeApp();
