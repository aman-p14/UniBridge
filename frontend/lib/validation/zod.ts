import { z } from "zod";

// Zod probes `new Function("")` to decide whether it may compile faster parsers. Our CSP has no
// 'unsafe-eval', so the probe is blocked and browsers (Firefox) log a CSP violation even though
// Zod catches it. `jitless` skips the probe; validation behaves exactly the same.
z.config({ jitless: true });

export { z };
