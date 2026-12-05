// Read tokens: a slot holds an opaque token that renew() replaces with one
// never seen before. A read captures the token when it starts and is current
// while the slot still holds it. Tokens compare by identity only; kind labels
// the slot and its tokens for debugging and the gate's witness test.
export function slot(kind) {
  let token = Symbol(kind);
  return Object.freeze({
    get token() { return token; },
    renew() { token = Symbol(kind); return token; },
  });
}

export const capture = (...slots) => Object.freeze(slots.map((value) => [value, value.token]));

export const current = (lease) => lease.every(([value, token]) => value.token === token);

export const lease = (...slots) => current.bind(null, capture(...slots));
