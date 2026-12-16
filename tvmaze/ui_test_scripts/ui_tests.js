(() => {
  const runButton = document.getElementById("run-ui-tests");
  const statusElement = document.getElementById("ui-test-status");
  const resultsElement = document.getElementById("ui-test-results");
  const pythonBackend =
    new URLSearchParams(window.location.search).get("backend") === "python";
  const testResults = [];
  let terminalLogErrors = 0;

  if (!pythonBackend) {
    runButton.disabled = true;
    statusElement.textContent =
      "UI tests require the Python server so results and reports can be recorded.";
    return;
  }

  function assert(condition, message) {
    if (!condition) {
      throw new Error(message);
    }
  }

  async function waitFor(predicate, failureMessage, timeoutMs = 12000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (predicate()) {
        return;
      }
      await new Promise((resolve) => window.setTimeout(resolve, 100));
    }
    throw new Error(failureMessage);
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || `Server returned HTTP ${response.status}.`);
    }
    return result;
  }

  async function logToTerminal(status, message) {
    await postJson("/api/ui-tests/log", { status, message });
  }

  function appendResult(result) {
    testResults.push(result);
    const item = document.createElement("li");
    item.dataset.result = result.status.toLowerCase();
    item.textContent = `${result.status}: ${result.name} — ${result.message}`;
    resultsElement.append(item);
  }

  async function runCase(name, callback) {
    let result;
    try {
      const message = await callback();
      result = {
        name,
        status: "PASS",
        message: message || "Check passed.",
        issue: "None; check passed.",
        resolution: "Not required.",
      };
    } catch (error) {
      result = {
        name,
        status: "FAIL",
        message: error.message || String(error),
        issue: error.message || String(error),
        resolution: "Not resolved automatically; investigate this failure.",
      };
    }
    appendResult(result);
    try {
      await logToTerminal(result.status, `${result.name}: ${result.message}`);
    } catch (error) {
      terminalLogErrors += 1;
      statusElement.textContent =
        `A test result could not be logged to the Python terminal: ${error.message}`;
    }
  }

  async function skipCase(name, message) {
    const result = {
      name,
      status: "SKIP",
      message,
      issue: "The OneDrive notification handoff cannot run without a synced folder.",
      resolution: "Configure OneDrive sync and the Power Automate email flow.",
    };
    appendResult(result);
    try {
      await logToTerminal(result.status, `${result.name}: ${result.message}`);
    } catch (error) {
      terminalLogErrors += 1;
      statusElement.textContent =
        `A test result could not be logged to the Python terminal: ${error.message}`;
    }
  }

  function selectTab(panelId) {
    const tab = document.querySelector(`.tab-button[data-panel="${panelId}"]`);
    assert(tab, `Could not find the tab for ${panelId}.`);
    tab.click();
    assert(!document.getElementById(panelId).hidden, `${panelId} did not open.`);
  }

  async function getSearchResults(searchTerm) {
    const response = await fetch(
      `/api/search/shows?q=${encodeURIComponent(searchTerm)}`,
      { headers: { Accept: "application/json" } }
    );
    if (!response.ok) {
      const payload = await response.json();
      throw new Error(payload.error || `TVmaze returned HTTP ${response.status}.`);
    }
    const results = await response.json();
    assert(Array.isArray(results), "TVmaze returned an invalid search response.");
    return results;
  }

  async function runUiTests() {
    runButton.disabled = true;
    resultsElement.replaceChildren();
    testResults.length = 0;
    terminalLogErrors = 0;
    statusElement.textContent = "Running UI tests against the live TVmaze service…";

    try {
      await logToTerminal("START", "Starting the TVmaze UI test checklist.");
    } catch (error) {
      terminalLogErrors += 1;
      statusElement.textContent = `Could not start terminal logging: ${error.message}`;
    }

    let testConfig = null;
    let testRun = null;
    let apiResults = [];
    let matchingResults = [];
    let uiSearchCompleted = false;

    await runCase("Configuration file exists and loads", async () => {
      const response = await fetch("/api/ui-tests/config", {
        headers: { Accept: "application/json" },
      });
      assert(response.ok, `Configuration check returned HTTP ${response.status}.`);
      testConfig = await response.json();
      assert(testConfig.configFileExists, "tvmaze_python/config.json was not found.");
      assert(testConfig.configLoaded, "The Python server did not load the configuration.");
      assert(
        typeof testConfig.searchTerm === "string" && testConfig.searchTerm.trim(),
        "The configured UI test search term is missing."
      );
      assert(
        Number.isFinite(testConfig.ratingThreshold),
        "The configured rating threshold is missing."
      );
      return `Loaded test keyword "${testConfig.searchTerm}" and rating threshold ${testConfig.ratingThreshold}.`;
    });

    await runCase("Timestamped UI test results folder is created", async () => {
      assert(testConfig, "Could not read the results folder settings.");
      testRun = await postJson("/api/ui-tests/start", {});
      assert(
        typeof testRun.runId === "string" && testRun.runId,
        "The server did not create a test run ID."
      );
      assert(
        testRun.folderName.startsWith(`${testConfig.resultsFolderPrefix} `),
        `The results folder name does not start with "${testConfig.resultsFolderPrefix}".`
      );
      assert(
        typeof testRun.resultsDirectory === "string" &&
          testRun.resultsDirectory.includes(testRun.folderName),
        "The timestamped results directory was not returned."
      );
      return `Created ${testRun.folderName} at ${testRun.resultsDirectory}.`;
    });

    await runCase("TVmaze API returns search data", async () => {
      assert(testConfig, "Could not read the configuration needed for the API check.");
      apiResults = await getSearchResults(testConfig.searchTerm);
      assert(apiResults.length > 0, "TVmaze returned no search results.");
      return `TVmaze returned ${apiResults.length} search results.`;
    });

    await runCase("Search results match the configured keyword", async () => {
      assert(apiResults.length > 0, "No API results are available to compare.");
      const normalizedTerm = testConfig.searchTerm.trim().toLocaleLowerCase();
      matchingResults = apiResults.filter((result) => {
        const name = result.show && result.show.name;
        return typeof name === "string" &&
          name.toLocaleLowerCase().includes(normalizedTerm);
      });
      assert(
        matchingResults.length > 0,
        `No returned show title contains "${testConfig.searchTerm}".`
      );
      return `${matchingResults.length} returned title(s) contain "${testConfig.searchTerm}".`;
    });

    await runCase("A matching result meets the rating threshold", async () => {
      assert(matchingResults.length > 0, "No matching API results are available.");
      const qualifyingResult = matchingResults.find((result) => {
        const rating = result.show.rating && result.show.rating.average;
        return typeof rating === "number" && rating >= testConfig.ratingThreshold;
      });
      assert(
        qualifyingResult,
        `No title match has a rating of ${testConfig.ratingThreshold} or higher.`
      );
      return `${qualifyingResult.show.name} is rated ${qualifyingResult.show.rating.average}, meeting the ${testConfig.ratingThreshold} threshold.`;
    });

    await runCase("Browser search displays results and highlights", async () => {
      assert(testConfig, "Could not read the configured search term.");
      selectTab("search-panel");
      const searchInput = document.getElementById("search-query");
      const searchForm = document.getElementById("search-form");
      searchInput.value = testConfig.searchTerm;
      searchForm.requestSubmit();
      await waitFor(
        () =>
          !searchForm.querySelector('button[type="submit"]').disabled &&
          document.getElementById("search-status").textContent.includes("matching shows found"),
        "The search form did not finish successfully."
      );
      const cards = document.querySelectorAll("#search-results .show-card");
      assert(cards.length > 0, "The browser search displayed no show cards.");
      const highlights = document.getElementById("search-highlights").textContent;
      assert(
        highlights.includes("High rated show found"),
        "The expected high-rating highlight was not displayed."
      );
      uiSearchCompleted = true;
      return `Displayed ${cards.length} show card(s) and the rating highlight.`;
    });

    await runCase("Search genre filter works", async () => {
      assert(uiSearchCompleted, "The browser search did not complete.");
      const genreFilter = document.getElementById("search-genre");
      const genreOption = Array.from(genreFilter.options).find((option) => option.value);
      assert(genreOption, "Search results did not provide a genre filter option.");
      genreFilter.value = genreOption.value;
      genreFilter.dispatchEvent(new Event("change", { bubbles: true }));
      const cards = Array.from(
        document.querySelectorAll("#search-results .show-card")
      );
      assert(cards.length > 0, "The genre filter removed all search results.");
      assert(
        cards.every((card) =>
          card.querySelector(".show-genres") &&
          card.querySelector(".show-genres").textContent.includes(genreOption.value)
        ),
        "At least one visible result does not match the selected genre."
      );
      genreFilter.value = "";
      genreFilter.dispatchEvent(new Event("change", { bubbles: true }));
      return `Filtered search results by ${genreOption.value}.`;
    });

    await runCase("Show details open and load", async () => {
      assert(uiSearchCompleted, "The browser search did not complete.");
      const detailsButton = document.querySelector(
        "#search-results .details-button"
      );
      assert(detailsButton, "No search result has a show-details button.");
      detailsButton.click();
      const dialog = document.getElementById("show-dialog");
      await waitFor(
        () =>
          dialog.open &&
          document.querySelector("#detail-content .detail-list dd"),
        "Show details did not load."
      );
      dialog.querySelector(".close-button").click();
      await waitFor(() => !dialog.open, "The show-details dialog did not close.");
      return "Opened a result, loaded its details, and closed the dialog.";
    });

    await runCase("TV schedule request works", async () => {
      selectTab("schedule-panel");
      const scheduleForm = document.getElementById("schedule-form");
      scheduleForm.requestSubmit();
      await waitFor(
        () =>
          !scheduleForm.querySelector('button[type="submit"]').disabled &&
          !document.getElementById("schedule-status").textContent.includes("Loading the"),
        "The schedule request did not finish."
      );
      const scheduleStatus = document.getElementById("schedule-status").textContent;
      assert(
        scheduleStatus.includes("episodes listed for"),
        scheduleStatus || "The schedule request failed."
      );
      return scheduleStatus;
    });

    await runCase("Top Rated scan, filters, and pause work", async () => {
      selectTab("top-panel");
      const scanButton = document.getElementById("scan-button");
      const stopButton = document.getElementById("stop-scan-button");
      const topStatus = document.getElementById("top-status");
      const hadRatedCards =
        document.querySelectorAll("#top-results .show-card").length > 0;
      scanButton.click();
      try {
        await waitFor(
          () => !stopButton.hidden,
          "The catalog scan did not start."
        );
        if (!hadRatedCards) {
          await waitFor(
            () => topStatus.textContent.includes("Scanned 1 catalog pages"),
            "The catalog did not return its first page.",
            20000
          );
        } else {
          await new Promise((resolve) => window.setTimeout(resolve, 700));
        }
        assert(
          document.querySelectorAll("#top-results .show-card").length > 0,
          "The catalog scan produced no rated show cards."
        );
        const genreFilter = document.getElementById("top-genre");
        const genreOption = Array.from(genreFilter.options).find(
          (option) => option.value
        );
        assert(genreOption, "The catalog did not provide a genre filter option.");
        genreFilter.value = genreOption.value;
        genreFilter.dispatchEvent(new Event("change", { bubbles: true }));
        const filteredCards = Array.from(
          document.querySelectorAll("#top-results .show-card")
        );
        assert(filteredCards.length > 0, "Top Rated genre filtering returned no cards.");
        assert(
          filteredCards.every((card) =>
            card.querySelector(".show-genres") &&
            card.querySelector(".show-genres").textContent.includes(genreOption.value)
          ),
          "Top Rated shows include a result outside the selected genre."
        );
        genreFilter.value = "";
        genreFilter.dispatchEvent(new Event("change", { bubbles: true }));
        const platformFilter = document.getElementById("top-platform");
        const platformOption = Array.from(platformFilter.options).find(
          (option) => option.value
        );
        assert(platformOption, "The catalog did not provide a network/platform filter option.");
        platformFilter.value = platformOption.value;
        platformFilter.dispatchEvent(new Event("change", { bubbles: true }));
        const platformCards = Array.from(
          document.querySelectorAll("#top-results .show-card")
        );
        assert(platformCards.length > 0, "Top Rated platform filtering returned no cards.");
        assert(
          platformCards.every((card) =>
            Array.from(card.querySelectorAll(".show-meta")).some((metadata) =>
              metadata.textContent.includes(platformOption.value)
            )
          ),
          "Top Rated shows include a result outside the selected network/platform."
        );
        platformFilter.value = "";
        platformFilter.dispatchEvent(new Event("change", { bubbles: true }));
        return `Scanned the catalog, filtered by ${genreOption.value} and ${platformOption.value}, and paused.`;
      } finally {
        if (!stopButton.hidden) {
          stopButton.click();
          await waitFor(
            () => stopButton.hidden,
            "The catalog scan did not stop after the pause request."
          );
        }
        assert(
          topStatus.textContent.startsWith("Paused after") ||
            topStatus.textContent.startsWith("Catalog complete") ||
            topStatus.textContent.startsWith("Catalog scan stopped"),
          "The catalog scan did not reach a stopped state."
        );
      }
    });

    await runCase("Export output files are created", async () => {
      assert(testConfig, "Could not read the configured search term.");
      assert(testRun, "Could not create a timestamped results folder.");
      const result = await postJson("/api/export/search", {
        runId: testRun.runId,
        searchTerm: testConfig.searchTerm,
      });
      assert(Array.isArray(result.files) && result.files.length >= 3, "The exporter did not return all report files.");
      assert(
        result.files.every(
          (file) =>
            typeof file.name === "string" &&
            Number.isInteger(file.sizeBytes) &&
            file.sizeBytes > 0
        ),
        "One or more export files are missing or empty."
      );
      return `Created ${result.files.length} non-empty files in ${result.outputDirectory}: ${result.files.map((file) => file.name).join(", ")}.`;
    });

    if (testConfig && testConfig.notificationDirectoryConfigured) {
      await runCase("OneDrive email notification handoff is configured", async () => {
        assert(
          typeof testConfig.notificationDirectory === "string" &&
            testConfig.notificationDirectory.trim(),
          "The OneDrive notification directory was not returned."
        );
        return `Completed reports will be copied to ${testConfig.notificationDirectory}.`;
      });
    } else {
      await skipCase(
        "OneDrive email notification handoff",
        "The OneDrive sync folder was not detected; no report can be sent to a Power Automate flow."
      );
    }

    selectTab("ui-tests-panel");
    const passed = testResults.filter((result) => result.status === "PASS").length;
    const failed = testResults.filter((result) => result.status === "FAIL").length;
    const skipped = testResults.filter((result) => result.status === "SKIP").length;
    let reportMessage = "";
    if (testRun) {
      try {
        const report = await postJson("/api/ui-tests/report", {
          runId: testRun.runId,
          results: testResults,
        });
        reportMessage = ` Test report saved to ${report.reportPath}.`;
        if (report.notificationFilePath) {
          reportMessage += ` OneDrive notification file created at ${report.notificationFilePath}.`;
        } else if (report.notificationError) {
          reportMessage += ` OneDrive notification copy failed: ${report.notificationError}.`;
        }
      } catch (error) {
        terminalLogErrors += 1;
        reportMessage = ` Could not save test report: ${error.message}`;
      }
    } else {
      reportMessage = " Could not save test report because the results folder was not created.";
    }

    const summary =
      `Finished: ${passed} passed, ${failed} failed, ${skipped} skipped.` +
      (terminalLogErrors
        ? ` Terminal/report logging errors: ${terminalLogErrors}.`
        : "") +
      reportMessage;
    statusElement.textContent = summary;
    try {
      await logToTerminal("SUMMARY", summary);
    } catch (error) {
      statusElement.textContent += ` Terminal summary logging failed: ${error.message}`;
    }
    runButton.disabled = false;
  }

  runButton.addEventListener("click", () => {
    runUiTests().catch((error) => {
      statusElement.textContent = `The test runner stopped unexpectedly: ${error.message}`;
      runButton.disabled = false;
      logToTerminal("FAIL", statusElement.textContent).catch(() => {
        terminalLogErrors += 1;
      });
    });
  });
})();
