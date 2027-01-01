// The signed receiver already binds the chosen hub origin at compilation.
// Leave ordinary unbundled runtime configuration with the existing CJS loader.
const machine=typeof TURTLE_HUB_ORIGIN==='string'?Object.freeze({hubOrigin:TURTLE_HUB_ORIGIN}):(await import('./machines.cjs')).default
export {machine}
