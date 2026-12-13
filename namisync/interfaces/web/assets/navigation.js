import { slot } from "./read_token.js";

// Where the user is: the page shown ("task" or "settings") and the selected
// task, which Settings keeps. go() is the only writer. Each move runs the leave
// protocol app.js supplies, with the old location still current, then renews
// the view token and moves; a field go() is not given keeps its value. A pane
// switch is a move within the task page that names its pane, so the protocol
// can tell it apart. The view reader exposes only the token: a read can lease
// it (read_token.js) but never renew it. An automatic move (the task-list
// fallback) renews the view token too, but only a user's move renews userMove,
// the identity a create compares against so only a user's move overtakes it.
const PAGES = new Set(["task", "settings"]);

export function createNavigation(leave) {
  if (typeof leave !== "function") throw new TypeError("navigation needs a leave protocol");
  const view = slot("view");
  const reader = Object.freeze({ get token() { return view.token; } });
  let location = Object.freeze({ page: "task", taskId: null });
  let userMove = Symbol("user-move");

  function go({ page = location.page, taskId = location.taskId, pane, automatic = false } = {}) {
    if (!PAGES.has(page)) throw new TypeError(`unknown page ${page}`);
    const from = location;
    leave(from, Object.freeze({ page, taskId, pane }));
    view.renew();
    if (!automatic) userMove = Symbol("user-move");
    location = Object.freeze({ page, taskId });
  }

  return Object.freeze({
    get location() { return location; },
    get userMove() { return userMove; },
    view: reader,
    go,
  });
}
