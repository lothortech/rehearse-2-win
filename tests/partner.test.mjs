import test from "node:test";
import assert from "node:assert/strict";
import {
  stripDirections,
  lineEndHeard,
  compareLine,
  detectCommand,
  promptText,
} from "../static/partner.mjs";
test("preserve words on both sides of an action", () => {
  assert.equal(stripDirections("Light it. (turns) Now!"), "Light it. Now!");
});
test("wait for final words", () => {
  assert.equal(lineEndHeard("We need another light", "we need"), false);
  assert.equal(
    lineEndHeard("We need another light", "we need another light"),
    true,
  );
});
test("command or dialogue", () => {
  assert.equal(detectCommand("Line!"), "line");
  assert.equal(detectCommand("Line please."), "line");
  assert.equal(detectCommand("Hold the line."), null);
  assert.equal(promptText("I can see the ship", 1), "I can see the");
});
test("contractions and omissions", () => {
  assert.equal(compareLine("I can't see it", "I can not see it").match, true);
  assert.equal(compareLine("I can't see it", "I can see it").match, false);
});
