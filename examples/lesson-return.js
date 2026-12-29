// SPDX-License-Identifier: Apache-2.0
// Return only to a verified lesson entry. Require contiguous local anchors and an exact same-folder source.
function bindLessonReturn(button) {
  const nav = globalThis.navigation;
  if (!button || !nav?.entries || location.protocol !== "file:") return;
  function source() {
    try {
      const entries = nav.entries();
      let i = nav.currentEntry.index;
      const page = location.href.split("#")[0];
      const file = page.slice(page.lastIndexOf("/")+1);
      if (!/^(Replay\.html|Lab\.html(?:\?lesson=(81|84))?)$/.test(file)) return;
      if (file !== "Replay.html") {
        while (i > 0 && (entries[i].url === page+"#edit" || entries[i].url === page+"#play")) i--;
      }
      if (!i || entries[i].url !== page) return;
      const from = entries[i-1];
      if (from.url === new URL("00-Start.html", page).href &&
          from.getState()?.mynurVisit === file) return from.index - nav.currentEntry.index;
    } catch {}
  }
  const sync = () => { button.hidden = !source(); };
  button.onclick = () => {
    const offset = source();
    if (!offset) return sync();
    // Cancelling an unsaved-draft warning must not trigger a second navigation.
    try { history.go(offset); } catch { button.hidden = true; }
  };
  nav.addEventListener("currententrychange", sync);
  addEventListener("pageshow", sync);
  sync();
}
bindLessonReturn(document.getElementById("return-lesson"));
