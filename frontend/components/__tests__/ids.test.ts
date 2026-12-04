import assert from "node:assert/strict";
import { test } from "node:test";
import { splitIds } from "../recordIds";

test("record ids come out as whole runs, so a table never breaks one at its hyphens", () => {
  assert.deepEqual(splitIds("Closest family SYN-FAM-D (INV-4), also SYN-US-4100001."), [
    { text: "Closest family ", id: false }, { text: "SYN-FAM-D", id: true }, { text: " (", id: false }, { text: "INV-4", id: true },
    { text: "), also ", id: false }, { text: "SYN-US-4100001", id: true }, { text: ".", id: false },
  ]);
  assert.deepEqual(splitIds("no ids here"), [{ text: "no ids here", id: false }]);
});
