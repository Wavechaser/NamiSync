import { slot } from "./read_token.js";

// Where the user is: the page shown ("task", "draft", "settings", "history", "locations" or "database"), the
// selected task, which the other pages keep, and History's selected run (its
// run token, or null for the run list), which the other pages keep too. go()
// is the only writer. Each move runs the leave protocol app.js supplies, with
// the old location still current, then renews the view token and moves; a
// field go() is not given keeps its value, except that a move which does not
// name the draft page (Edit setup, M2-B9a) returns from it to the task page. A pane switch is a move within the
// task page that names its pane, so the protocol can tell it apart; opening a
// run and going back to the run list are moves within History. The view reader
// exposes only the token: a read can lease it (read_token.js) but never renew
// it. An automatic move (the task-list fallback) renews the view token too, but
// only a user's move renews userMove, the identity a create compares against so
// only a user's move overtakes it.
const PAGES = new Set(["task", "draft", "settings", "history", "locations", "database"]);

export function createNavigation(leave) {
  if (typeof leave !== "function") throw new TypeError("navigation needs a leave protocol");
  const view = slot("view");
  const reader = Object.freeze({ get token() { return view.token; } });
  let location = Object.freeze({ page: "task", taskId: null, run: null });
  let userMove = Symbol("user-move");

  function go({ page = location.page === "draft" ? "task" : location.page, taskId = location.taskId,
    run = location.run, pane, automatic = false } = {}) {
    if (!PAGES.has(page)) throw new TypeError(`unknown page ${page}`);
    if (run !== null && typeof run !== "string") throw new TypeError("a selected run is a run token or null");
    const from = location;
    leave(from, Object.freeze({ page, taskId, run, pane }));
    view.renew();
    if (!automatic) userMove = Symbol("user-move");
    location = Object.freeze({ page, taskId, run });
  }

  return Object.freeze({
    get location() { return location; },
    get userMove() { return userMove; },
    view: reader,
    go,
  });
}
