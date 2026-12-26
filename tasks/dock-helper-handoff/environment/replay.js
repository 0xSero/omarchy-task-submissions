"use strict";

const { render } = require("./dock");
const frames = require("./trace.json");

for (const [i, frame] of frames.entries()) {
  console.log("frame", i + 1, JSON.stringify(render(frame)));
}
