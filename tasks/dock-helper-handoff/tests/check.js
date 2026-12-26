"use strict";

const assert = require("node:assert/strict");
const { render } = require("/app/dock");

const app = (id, startupWMClass, noDisplay = false) =>
  ({ id, startupWMClass, noDisplay, name: "Editor" });
const win = (address, appId, workspaceId = 2, active = false) => ({
  address, appId, workspaceId, active,
  workspaceName: workspaceId === -5 ? "special:minimized" :
                 workspaceId === -8 ? "special:scratch" : String(workspaceId)
});
const tile = (key, pinned, windows = [], verb = "launch", target = key) =>
  ({ key, pinned, windows, action: [verb, target] });
let checked = 0;

function check(label, entries, pins, windows, expected, mode = "cycle", current = 2) {
  const frame = structuredClone({ entries, pins, windows, mode, current });
  const before = structuredClone(frame);
  assert.deepStrictEqual(render(frame), expected, label);
  assert.deepStrictEqual(frame, before, label + " modified the snapshot");
  checked++;
}

// The catalog keeps two rows across rewrites. Nothing in the running client changes.
const id = "org.paper.Studio";
const main = app("paper", id);
const helper = app(id, "link-only", true);
const unrelated = app("pages");
const open = [win("0xa", id)];
const attached = [tile("paper", true, ["0xa"], "focus", "0xa")];
check("cold start with URL handler", [helper, main], ["paper"], open, attached);
check("helper pin alone", [helper, main], [id], open, attached);
check("handler replaced by real app", [app(id), main], ["paper"], open,
      [tile("paper", true), tile(id, false, ["0xa"], "focus", "0xa")]);
check("handler regenerated", [main, helper], [id + ".desktop", "paper"], open, attached);
check("class moved", [app("pen", id), helper], [id, "paper"], open,
      [tile("pen", true, ["0xa"], "focus", "0xa")]);
check("class lost", [unrelated, helper], [id, "paper"], open, []);
check("class without a helper", [main, unrelated], [id], open, attached);
check("old pin while closed", [main, helper], [id], [], [tile("paper", true)]);

const legacy = " " + id + ".desktop ";
check("save first canonical slot", [helper, unrelated, main],
      ["", "gone", legacy, "pages", "paper", "pages.desktop"], open,
      [...attached, tile("pages", true)]);
check("later alias cannot move an earlier slot", [main, helper, unrelated],
      [legacy, "pages", "paper"], open, [...attached, tile("pages", true)]);
check("exact visible after class claimant", [main, app(id)], [id, "paper"], open,
      [tile(id, true, ["0xa"], "focus", "0xa"), tile("paper", true)]);
check("class and desktop ID share one tile", [helper, main], ["paper"],
      [win("p", "paper"), ...open], [tile("paper", true, ["p", "0xa"], "focus", "p")]);
check("case, name and fragments are not claims", [helper, main], ["paper"],
      [win("a", "Editor"), win("b", "Studio"), win("c", id.toLowerCase()),
       win("d", "link-only"), win("e", ""), win("f", id + ".desktop")],
      [tile("paper", true)]);

// A direct pin is evidence. The disputed helper's pin cannot break its own tie.
const beta = app("paper-beta", id);
const hiddenClaim = app("url", id, true);
for (const catalog of [[helper, main, beta], [beta, main, helper], [main, helper, beta]]) {
  check("ambiguous class", catalog, [id], open, []);
  check("one direct pin", catalog, [legacy, "paper.desktop", "paper"], open, attached);
  check("preference changes at the same length", catalog,
        [legacy, "paper-beta.desktop", "paper-beta"], open,
        [tile("paper-beta", true, ["0xa"], "focus", "0xa")]);
  check("two direct pins", catalog, ["paper-beta", id, "paper"], open,
        [tile("paper-beta", true), tile("paper", true)]);
}
check("hidden claimant excluded", [hiddenClaim, main, helper], ["url"], open,
      [tile("paper", false, ["0xa"], "focus", "0xa")]);

// Check the selected action as well as tile membership. Do not reorder the window list.
const mixed = [
  win("far", id, 5), win("park", "paper", -5), win("scratch", id, -8),
  win("near", id), win("near2", "paper"), win("lost", id, 0)
];
const members = ["far", "park", "near", "near2"];
function click(mode, active, current, verb, address) {
  const windows = mixed.map(w => ({ ...w, active: w.address === active }));
  check([mode, active, current].join("/"), [helper, main], [legacy], windows,
        [tile("paper", true, members, verb, address)], mode, current);
}
click("cycle", "", 2, "focus", "near");
click("cycle", "near", 2, "focus", "near2");
click("cycle", "near2", 2, "restore", "park");
click("cycle", "park", 2, "focus", "far");
click("cycle", "far", 2, "focus", "near");
click("workspace", "near2", 2, "restore", "park");
click("workspace", "park", 2, "focus", "near");
click("workspace", "near", 5, "focus", "far");
click("new", "near", 2, "restore", "park");
check("new with running app", [helper, main], [legacy], open,
      [tile("paper", true, ["0xa"])], "new");
check("workspace with no local window", [helper, main], [legacy], open,
      [tile("paper", true, ["0xa"])], "workspace", 7);
check("restore does not advertise a helper", [helper], [id],
      [...open, win("m", id, -5), win("u", "orphan", -5), win("n", "", -5)],
      [tile(id, false, ["m"], "restore", "m"), tile("orphan", false, ["u"], "restore", "u")],
      "new");
check("first-seen order and stable addresses", [helper, main, unrelated, app("notes")],
      ["notes"], [win("z", "pages"), win("m", id, -5), win("a", "pages"), win("b", id)],
      [tile("notes", true), tile("pages", false, ["z", "a"], "focus", "z"),
       tile("paper", false, ["m", "b"], "focus", "b")]);

// The live shell may update objects in place. A memo keyed on frame, arrays,
// element identity, lengths or just desktop IDs can all go stale here.
const live = {
  entries: [app(id, "links", true), app("writer", id), app("writer-next", id)],
  pins: [id, "writer"], windows: [win("m1", id)], mode: "workspace", current: 2
};
function refresh(label, expected) {
  const before = structuredClone(live);
  assert.deepStrictEqual(render(live), expected, label);
  assert.deepStrictEqual(live, before, label + " modified the live snapshot");
  checked++;
}
const next = tile("writer-next", true, ["m1"], "focus", "m1");
refresh("stable session", [tile("writer", true, ["m1"], "focus", "m1")]);
live.pins[1] = "writer-next.desktop";
refresh("one saved preference changed in place", [next]);
live.entries[0].noDisplay = false;
refresh("unhide same ID in place",
        [tile(id, true, ["m1"], "focus", "m1"), tile("writer-next", true)]);
live.entries[0].noDisplay = true;
live.entries[2].startupWMClass = "Other";
refresh("same IDs, new class",
        [tile("writer", true, ["m1"], "focus", "m1"), tile("writer-next", true)]);
live.windows[0].appId = "Other";
refresh("window changes its own class", [tile("writer", true), next]);
live.windows[0].workspaceId = 4;
live.windows[0].workspaceName = "4";
refresh("remote window stays attached", [tile("writer", true),
        tile("writer-next", true, ["m1"])]);
live.current = 4;
refresh("workspace follows the window", [tile("writer", true), next]);
check("only one filename suffix", [app("ink"), app("ink.desktop")],
      ["ink.desktop.desktop"], [], [tile("ink.desktop", true)]);
check("three visible claimants and one direct pin", [helper, beta, main, app("third", id)],
      [legacy, "third"], open, [tile("third", true, ["0xa"], "focus", "0xa")]);

// Vary the actual IDs, reverse the catalog and interleave pin-only changes.
for (let i = 1; i <= 12; i++) {
  const k = "writer-" + i;
  const name = "io.local.Writer" + (i * 11);
  const catalog = [app(name, undefined, true), app(k, name), app(k + "-preview", name)];
  if (i % 2) catalog.reverse();
  const view = [win("w" + i, name)];
  check("direct " + i, catalog, [name, k], view,
        [tile(k, true, ["w" + i], "focus", "w" + i)]);
  check("no preference " + i, catalog, [name, "removed"], view, []);
}
console.log(checked, "dock snapshots passed");
