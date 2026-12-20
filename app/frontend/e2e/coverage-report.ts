import { readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import libCoverage from "istanbul-lib-coverage";
import libReport from "istanbul-lib-report";
import reports from "istanbul-reports";
import { COVERAGE_DIR } from "./fixtures";

/**
 * Global teardown of E2E_COVERAGE=1 runs: merges every test's counters into
 * coverage/lcov.info, which SonarQube Cloud reads (sonar.javascript.lcov.reportPaths).
 */
export default function coverageReport() {
  if (!process.env.E2E_COVERAGE) return;
  const map = libCoverage.createCoverageMap({});
  let files: string[] = [];
  try {
    files = readdirSync(COVERAGE_DIR).filter((name) => name.endsWith(".json"));
  } catch {
    return;
  }
  for (const name of files) map.merge(JSON.parse(readFileSync(`${COVERAGE_DIR}/${name}`, "utf8")));
  const context = libReport.createContext({ dir: "coverage", coverageMap: map });
  reports.create("lcovonly", { file: "lcov.info" }).execute(context);
  // SonarQube resolves paths from the repository root; the tests run from app/frontend.
  const lcov = readFileSync("coverage/lcov.info", "utf8").replace(/^SF:(?!\/)/gm, "SF:app/frontend/");
  writeFileSync("coverage/lcov.info", lcov);
  reports.create("text-summary").execute(context);
  rmSync(COVERAGE_DIR, { recursive: true, force: true });
}
