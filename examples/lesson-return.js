// SPDX-License-Identifier: Apache-2.0
// Return only to a verified lesson or start page, across contiguous local anchors.
function bindLessonReturn(button) {
  const nav = globalThis.navigation;
  if (!button || !nav?.entries || location.protocol !== "file:") return;
  function source() {
    try {
      const entries = nav.entries();
      let i = nav.currentEntry.index;
      const page = location.href.split("#")[0];
      const file = page.slice(page.lastIndexOf("/")+1);
      if (!/^(Replay\.html|Lab\.html(?:\?(lesson=(81|84)|warmup=(81|83|84)))?)$/.test(file)) return;
      if (file !== "Replay.html") {
        while (i > 0 && (entries[i].url === page+"#edit" || entries[i].url === page+"#play")) i--;
      }
      if (!i || entries[i].url !== page) return;
      const from = entries[i-1];
      const offset = from.index - nav.currentEntry.index;
      if (from.url === new URL("00-Start.html", page).href &&
          from.getState()?.mynurVisit === file && !file.includes("warmup=")) {
        return {offset, label:"返回体验课"};
      }
      const home = new URL("../从这里开始.html", page).href;
      if ((from.url === home || from.url === home+"#play") &&
          from.getState()?.mynurHome === "Classroom/"+file && !file.includes("lesson=")) {
        return {offset, label:"返回首页"};
      }
    } catch {}
  }
  const sync = () => {
    const route = source();
    button.hidden = !route;
    if (!route) return;
    button.setAttribute("aria-label", route.label);
    button.title = route.label;
    button.querySelector("span").textContent = route.label;
  };
  button.onclick = () => {
    const route = source();
    if (!route) return sync();
    // Cancelling an unsaved-draft warning must not trigger a second navigation.
    try { history.go(route.offset); } catch { button.hidden = true; }
  };
  nav.addEventListener("currententrychange", sync);
  addEventListener("pageshow", sync);
  sync();
}
bindLessonReturn(document.getElementById("return-lesson"));
