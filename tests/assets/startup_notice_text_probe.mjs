// Runs the host's real startup-notice text scripts (B21 O2b) against a small
// fake DOM: an existing text node changes in place, an empty line is filled
// once, a missing element is left alone, and any wording round-trips.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

class FakeText {
  constructor(data) {
    this.nodeType = 3;
    this.parent = null;
    this.writes = 0;
    this.value = data;
  }

  get data() {
    return this.value;
  }

  set data(value) {
    this.value = String(value);
    this.writes += 1;
  }

  get nextSibling() {
    const siblings = this.parent.children;
    return siblings[siblings.indexOf(this) + 1] ?? null;
  }
}

class FakeElement {
  constructor(...children) {
    this.children = [];
    this.textContentWrites = [];
    for (const child of children) this.adopt(child);
  }

  adopt(child) {
    child.parent = this;
    this.children.push(child);
  }

  get firstChild() {
    return this.children[0] ?? null;
  }

  get textContent() {
    return this.children.map((child) => child.data).join("");
  }

  set textContent(value) {
    this.textContentWrites.push(value);
    for (const child of this.children) child.parent = null;
    this.children = [];
    if (value !== "") this.adopt(new FakeText(String(value)));
  }
}

function run(script, selector, element) {
  const queries = [];
  const document = {
    querySelector(query) {
      queries.push(query);
      return query === selector ? element : null;
    },
  };
  // Only `document` exists: the script may reach nothing else.
  vm.runInNewContext(script, { document });
  assert.deepEqual(queries, [selector]);
}

const cases = JSON.parse(readFileSync(process.argv[2], "utf8"));
assert.ok(cases.length > 0);
for (const { selector, text, script } of cases) {
  // An existing single text node keeps its identity; only its data changes.
  const node = new FakeText("Starting NamiSync");
  const line = new FakeElement(node);
  run(script, selector, line);
  assert.equal(line.firstChild, node, "the text node was replaced");
  assert.equal(line.children.length, 1);
  assert.equal(node.data, text);
  assert.equal(node.writes, 1);
  assert.deepEqual(line.textContentWrites, []);

  // An empty line is filled once.
  const empty = new FakeElement();
  run(script, selector, empty);
  assert.deepEqual(empty.textContentWrites, [text]);
  assert.equal(empty.children.length, 1);
  assert.equal(empty.firstChild.data, text);

  // Anything but one text node is replaced whole.
  const mixed = new FakeElement(new FakeText("a"), new FakeText("b"));
  run(script, selector, mixed);
  assert.deepEqual(mixed.textContentWrites, [text]);
  assert.equal(mixed.textContent, text);

  // A missing element is left alone.
  run(script, selector, null);
}
process.stdout.write("ok\n");
