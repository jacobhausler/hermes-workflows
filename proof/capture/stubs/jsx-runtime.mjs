// react/jsx-runtime stub for the capture fixture: plain element objects,
// consumed by ./react.mjs (the micro renderer). plugin.js writes jsx()/jsxs()
// calls directly — no JSX syntax — so this is the entire runtime contract.
export const Fragment = Symbol.for('wf-fixture.fragment')
export const jsx = (type, props = {}, key = null) => ({ type, props, key })
export const jsxs = jsx
