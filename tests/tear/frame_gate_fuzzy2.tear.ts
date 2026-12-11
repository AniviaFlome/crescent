// Tear model test for FrameGate fuzzy mode at stable_ticks=2: a new
// group needs three consecutive same-group offers to settle (the
// dissimilar first offer resets the stable counter), which exercises
// settle counting through jitter plus the seed preset counter.
// See frame_gate_fuzzy_lib.ts for the shared spec and oracle design.
//
// Run: nix develop -c npm run test:tear

import { frameGateFuzzyTest } from "./frame_gate_fuzzy_lib.ts";

export default frameGateFuzzyTest(2, "frame-gate-fuzzy-ticks2");
