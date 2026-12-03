// One owner for the task bags that probes and the component gallery build.
// The gallery child inlines this source as a classic script after removing
// each declaration's module keyword, so the file holds only function
// declarations: no module dependencies and no top-level side effects.

// A task bag holding exactly the given fields.
export function taskFixture(fields = {}) {
  return { ...fields };
}

// A copy of a task bag with the given fields replaced.
export function taskWith(task, fields = {}) {
  return { ...task, ...fields };
}
