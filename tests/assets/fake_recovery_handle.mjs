// Page probes supply recovery facts; production bridge.js owns recovery behavior.
// message is the recovery's cause, as bridge.js gives it; none by default.
export function fakeRecoveryHandle({
  state = "unavailable", canCheck = false, checking = false,
  message = null, check = () => Promise.resolve(null),
} = {}) {
  return { state, canCheck, checking, message, check };
}
