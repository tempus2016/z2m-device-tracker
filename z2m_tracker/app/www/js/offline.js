// Shepherd sidebar script (offline): the last snapshot, kept in this browser so the page can open before the app answers.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // ------------------------------------------------------------ deciding (pure: tests/test_offline.py runs it in node)
  // A stored copy is { at: ms when saved, version: app version that made it, json: the api/devices reply as text }.
  const OFFLINE_MAX_AGE_MS = 7 * 86400000;
  // About 8 MB. Counted in characters: the reply is nearly all ASCII, and counting bytes would mean encoding it all.
  const OFFLINE_MAX_CHARS = 8000000;
  // Requests failing for longer than this: the banner says how old the data on screen is.
  const OFFLINE_DOWN_MS = 20000;
  // A busy network makes a new snapshot every few seconds: one copy in this time is enough.
  const OFFLINE_SAVE_MS = 30000;
  // A copy stamped a little ahead of the clock is fine (the clock was set back); further ahead it can't be trusted.
  const OFFLINE_SKEW_MS = 300000;
  // Shown only when it came from this app version (another version may draw the data differently) and is under 7 days old.
  const offlineUsable = (stored, now, version) => !!stored && typeof stored === "object" && typeof stored.json === "string" && stored.json.length > 0
    && typeof version === "string" && version !== "" && stored.version === version
    && Number.isFinite(stored.at) && now - stored.at < OFFLINE_MAX_AGE_MS && stored.at - now <= OFFLINE_SKEW_MS;
  const offlineFits = (json) => typeof json === "string" && json.length > 0 && json.length <= OFFLINE_MAX_CHARS;
  // Demo data is never kept: it would come back later looking like the real network.
  // Demo mode marks its snapshot with "demo": the number of invented devices.
  const offlineDemo = (data) => !!data && !!data.demo;
  const offlineParse = (stored) => { try { const d = JSON.parse(stored.json); return d && typeof d === "object" && Array.isArray(d.devices) ? d : null; } catch (e) { return null; } };
  const offlineSaveDue = (saved, now, dirty) => !!dirty || !saved || now - saved >= OFFLINE_SAVE_MS;
  // The time the banner names, or null for no "Showing what Shepherd knew" banner: a stored copy is on screen,
  // or live data was and requests have failed for a while. A page that failed to draw keeps its own error.
  const offlineBannerAt = (s, now) => s.stale || (!s.broken && s.loadedAt && s.down && now - s.down > OFFLINE_DOWN_MS ? s.loadedAt : null);
  // Changes that delete data: the copy is removed at once, not at the next save.
  const offlineForgets = (path) => /^api\/(forget|forget_removed|restore)$/.test(String(path));
  if (typeof module !== "undefined" && module.exports) module.exports = { offlineUsable, offlineFits, offlineDemo, offlineParse, offlineSaveDue, offlineBannerAt, offlineForgets, OFFLINE_MAX_AGE_MS, OFFLINE_MAX_CHARS, OFFLINE_DOWN_MS, OFFLINE_SAVE_MS, OFFLINE_SKEW_MS };

  // ------------------------------------------------------------ storage
  // IndexedDB, because a snapshot can be larger than localStorage allows. Every failure (private window,
  // storage blocked, full disk) ends in null and the page carries on without a copy.
  // Home Assistant serves every app from one address, so the copy is filed under this app's own path.
  const OFFLINE = { saved: 0, dirty: false, demoCleared: false };
  const offlineDb = () => new Promise((resolve) => {
    let done = false;
    const end = (db) => { if (done) { try { db?.close(); } catch (e) { /* already closed */ } return; } done = true; resolve(db); };
    // Some browsers never answer when storage is blocked.
    setTimeout(() => end(null), 1500);
    try {
      const rq = indexedDB.open("shepherd-offline", 1);
      rq.onupgradeneeded = () => { rq.result.createObjectStore("snapshots"); };
      rq.onsuccess = () => end(rq.result);
      rq.onerror = () => end(null);
      rq.onblocked = () => end(null);
    } catch (e) { end(null); }
  });
  const offlineTx = async (mode, run) => {
    const db = await offlineDb();
    if (!db) return null;
    return new Promise((resolve) => {
      const end = (v) => { try { db.close(); } catch (e) { /* already closed */ } resolve(v); };
      try {
        const tx = db.transaction("snapshots", mode), rq = run(tx.objectStore("snapshots"));
        tx.oncomplete = () => end(rq.result ?? null);
        tx.onerror = () => end(null);
        tx.onabort = () => end(null);
      } catch (e) { end(null); }
    });
  };
  const offlineRead = () => offlineTx("readonly", (s) => s.get(location.pathname));
  const offlineWrite = (rec) => offlineTx("readwrite", (s) => s.put(rec, location.pathname));
  const offlineClear = () => offlineTx("readwrite", (s) => s.delete(location.pathname));

  // ------------------------------------------------------------ page
  // The app version, written into the page by the server, so it is known before the app answers anything.
  const appVersion = () => document.body.dataset.app || "";
  // load() calls this with each live snapshot it has drawn.
  const offlineKeep = (data) => {
    if (offlineDemo(data)) { if (!OFFLINE.demoCleared) { OFFLINE.demoCleared = true; offlineClear(); } return; }
    const now = Date.now();
    if (!appVersion() || !offlineSaveDue(OFFLINE.saved, now, OFFLINE.dirty)) return;
    OFFLINE.saved = now; OFFLINE.dirty = false;
    let json;
    try { json = JSON.stringify(data); } catch (e) { return; }
    // Too large to keep: an older, smaller copy must not stay behind as if it were the latest.
    if (offlineFits(json)) offlineWrite({ at: now, version: appVersion(), json }); else offlineClear();
  };
  // api() calls this after every change it sent: the next snapshot is saved without waiting.
  const offlineTouched = (path) => { OFFLINE.dirty = true; if (offlineForgets(path)) offlineClear(); };
  // Start-up: draw the stored copy if live data has not arrived first. The banner waits a moment, so a
  // normal start (live data within a second) does not flash a warning.
  const offlineShow = async () => {
    const rec = await offlineRead();
    if (state.data || !offlineUsable(rec, Date.now(), appVersion())) return;
    const data = offlineParse(rec);
    if (!data) { offlineClear(); return; }
    state.data = data; state.stale = rec.at;
    state.byIeee = new Map(data.devices.map((d) => [d.ieee, d]));
    document.body.dataset.stack = data.stack || "z2m";
    try { render(); }
    catch (err) {
      console.error("Shepherd: drawing the stored copy failed", err);
      state.data = null; state.stale = null; state.byIeee = new Map(); $("#view").innerHTML = "";
      offlineClear();
      return;
    }
    if (state.down) connBanner(false); else setTimeout(() => { if (state.stale) connBanner(!state.down); }, 800);
  };
