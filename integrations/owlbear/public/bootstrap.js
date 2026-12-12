(() => {
  const status = document.querySelector("#scene-status");
  const message = document.querySelector("#message");
  const connect = document.querySelector("#connect");
  const apiInput = document.querySelector("#api-url");

  function showMessage(text, type = "") {
    message.textContent = text;
    message.className = `message ${type}`;
  }

  connect.addEventListener("click", async () => {
    const base = apiInput.value.trim().replace(/\/$/, "");
    if (!base.startsWith("http://127.0.0.1") && !base.startsWith("http://localhost")) {
      showMessage("Use the Toolbox API running on this computer.", "error");
      return;
    }

    connect.disabled = true;
    showMessage("Connecting to the Toolbox API...");
    try {
      const response = await fetch(`${base}/api/encounters`);
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || `API returned ${response.status}`);
      }
      window.dispatchEvent(
        new CustomEvent("toolbox-encounters-loaded", { detail: result.encounters }),
      );
      showMessage(`Connected to DM Toolbox - ${result.encounters.length} encounter(s)`, "success");
      if (!window.__toolboxOwlbearReady) {
        status.textContent = window.__toolboxOwlbearDiagnostic
          ? `Toolbox connected - ${window.__toolboxOwlbearDiagnostic}`
          : window.__toolboxOwlbearScriptLoaded
            ? "Toolbox connected - waiting for Owlbear scene access..."
            : "Toolbox connected - extension app script is not running; see the error below.";
      }
    } catch (error) {
      showMessage(
        `Could not reach ${base}: ${error.message}. Check that the Toolbox API is running.`,
        "error",
      );
    } finally {
      connect.disabled = false;
    }
  });

  window.addEventListener("error", (event) => {
    if (event.message) showMessage(`Extension startup error: ${event.message}`, "error");
  });
  window.addEventListener("unhandledrejection", (event) => {
    showMessage(`Extension startup error: ${event.reason?.message || event.reason}`, "error");
  });

  window.setTimeout(() => {
    if (!window.__toolboxOwlbearScriptLoaded) {
      const fileLoaded = window.__toolboxOwlbearFileLoaded;
      const reason = fileLoaded === false
        ? "The extension app file failed to load from localhost:5173."
        : fileLoaded === true
          ? "The app file loaded, but its Owlbear SDK initialization failed."
          : "The app file did not finish loading from localhost:5173.";
      window.__toolboxOwlbearDiagnostic = reason;
      status.textContent = `Toolbox connected - ${reason}`;
      showMessage(`${reason} Check the local extension server and reopen this popover.`, "error");
    } else if (!window.__toolboxOwlbearReady) {
      const hasRoomReference = new URLSearchParams(window.location.search).has("obrref");
      const available = Boolean(window.__toolboxOwlbearAvailable);
      const reason = !hasRoomReference || !available
        ? `Owlbear room reference missing (obrref: ${hasRoomReference ? "present" : "missing"}; SDK embedded: ${available ? "yes" : "no"}).`
        : "Room reference is present, but Owlbear has not completed the SDK handshake.";
      window.__toolboxOwlbearDiagnostic = reason;
      status.textContent = `Toolbox connected - ${reason}`;
      showMessage(`${reason} Check the extension is enabled in this room.`, "error");
    }
  }, 3500);
})();
