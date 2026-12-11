// Tear model test for FrameGate fuzzy mode at stable_ticks=1.
// See frame_gate_fuzzy_lib.ts for the shared spec and oracle design.
//
// Run: nix develop -c npm run test:tear

import { frameGateFuzzyTest } from "./frame_gate_fuzzy_lib.ts";

export default frameGateFuzzyTest(1, "frame-gate-fuzzy");
