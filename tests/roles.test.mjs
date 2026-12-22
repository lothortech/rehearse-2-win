import test from "node:test";
import assert from "node:assert/strict";
import { makeRoles } from "../static/roles.mjs";

test("individual roles inherit shared turns, including names with spaces", () => {
  const lines = ["MIRA. FAY, ROSE LEE & KAY", "THE GIRLS", "ALL", "ALL BUT MIRA", "JON", "KAY & THE GIRLS", "DRUMS 1,2 &3"].map((character,i)=>({
    character, kind:"dialogue", scene_id:i===4 ? 2 : 1,
  }));
  const groups = {"THE GIRLS":["MIRA","KAY","FEMALE ENSEMBLE"],"DRUMS 1,2 &3":["DRUM 1","DRUM 2","DRUM 3"]};
  const r = makeRoles({lines},{groups,ensemble:["ENSEMBLE"]});
  for (const name of ["MIRA","FAY","ROSE LEE","KAY"]) assert.ok(r.has(lines[0],name));
  assert.ok(!r.has(lines[0],"ROSE"));
  assert.ok(r.has(lines[1],"FEMALE ENSEMBLE"));
  assert.ok(r.has(lines[2],"FAY"));
  assert.ok(r.has(lines[2],"ENSEMBLE"));
  assert.ok(!r.has(lines[2],"JON"));
  assert.ok(!r.has(lines[3],"MIRA"));
  assert.ok(r.has(lines[5],"MIRA"));
  assert.ok(r.has(lines[6],"DRUM 2"));
  assert.ok(!r.names.some(n=>n.includes("&")||n==="ALL"||n==="THE GIRLS"));
  assert.equal(r.names.filter(n=>n==="KAY").length,1);
});
