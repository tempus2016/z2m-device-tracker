// Shepherd sidebar script (rooms): the Devices tab's Rooms view, devices grouped by area with each room's health. No page access, so node can test it.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  // roomsOf(items, compare) -> the rooms, worst first, then by name, with the devices without an area last.
  // Each item holds only the facts the grouping needs: { ieee, name, area, lines: [{ kind, label, level }],
  // update, gone }. level is "bad" (stopped working) or "warn". gone: removed or no longer listened to.
  // A room: { area ("" = no area), count, level ("bad", "warn", "ok" or "none"), lines: [{ ieee, name, kind,
  // label, level }] worst first, fine, updates, gone, ieees: [ieee] in the order the items came }.
  // level "none": nothing to judge, a room with only gone devices or the healthy devices without an area.
  const ROOM_RANK = { bad: 0, warn: 1, ok: 2, none: 3 };
  const ROOM_LINES = 3;
  const roomsOf = (items, compare = (a, b) => a.localeCompare(b)) => {
    const rooms = new Map();
    for (const x of items) {
      const area = String(x.area || "").trim();
      let room = rooms.get(area);
      if (!room) rooms.set(area, (room = { area, count: 0, level: "none", lines: [], fine: 0, updates: 0, gone: 0, ieees: [] }));
      room.count += 1;
      room.ieees.push(x.ieee);
      if (x.gone) { room.gone += 1; continue; }
      if (x.update) room.updates += 1;
      const lines = x.lines || [];
      if (!lines.length) room.fine += 1;
      for (const l of lines) room.lines.push({ ieee: x.ieee, name: x.name, kind: l.kind, label: l.label, level: l.level === "bad" ? "bad" : "warn" });
    }
    for (const room of rooms.values()) {
      // A stable sort: within a level the lines keep the order of the list they came from.
      room.lines.sort((a, b) => ROOM_RANK[a.level] - ROOM_RANK[b.level]);
      room.level = room.lines.length ? room.lines[0].level : room.area && room.fine ? "ok" : "none";
    }
    return [...rooms.values()].sort((a, b) => (a.area ? 0 : 1) - (b.area ? 0 : 1) || ROOM_RANK[a.level] - ROOM_RANK[b.level] || compare(a.area, b.area));
  };
  // The lines a card shows before it is opened, and how many it leaves out.
  const roomTop = (room, max = ROOM_LINES) => ({ shown: room.lines.slice(0, max), more: Math.max(0, room.lines.length - max) });
  if (typeof module !== "undefined") module.exports = { roomsOf, roomTop };
