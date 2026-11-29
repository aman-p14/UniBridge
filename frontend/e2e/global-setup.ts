import { existsSync, readFileSync, rmSync } from "node:fs";

import { setVerificationSwitchDirectly, SWITCH_MARKER } from "./support/app";

/**
 * Repairs platform-wide state that an interrupted run left behind. Today: the D4c verification
 * switch. The switch test writes a marker with the state it found before changing anything and
 * removes it after restoring; a marker still here means that run was killed mid-test.
 */
export default function globalSetup() {
  if (!existsSync(SWITCH_MARKER)) return;
  const { paused } = JSON.parse(readFileSync(SWITCH_MARKER, "utf8")) as { paused: boolean };
  setVerificationSwitchDirectly(paused, "E2E cleanup: restored the state found before an interrupted switch test");
  rmSync(SWITCH_MARKER);
}
