(() => {
  const status = document.querySelector("#scene-status");
  const message = document.querySelector("#message");

  function showMessage(text, type = "") {
    message.textContent = text;
    message.className = `message ${type}`;
  }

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
      status.textContent = `Owlbear extension - ${reason}`;
      showMessage(`${reason} Check the local extension server and reopen this popover.`, "error");
    } else if (!window.__toolboxOwlbearReady) {
      const hasRoomReference = new URLSearchParams(window.location.search).has("obrref");
      const available = Boolean(window.__toolboxOwlbearAvailable);
      const reason = !hasRoomReference || !available
        ? `Owlbear room reference missing (obrref: ${hasRoomReference ? "present" : "missing"}; SDK embedded: ${available ? "yes" : "no"}).`
        : "Room reference is present, but Owlbear has not completed the SDK handshake.";
      window.__toolboxOwlbearDiagnostic = reason;
      status.textContent = `Owlbear extension - ${reason}`;
      showMessage(`${reason} Check the extension is enabled in this room.`, "error");
    }
  }, 3500);
})();
