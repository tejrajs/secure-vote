/**
 * scripts/export_abis.js — Export compiled ABIs to blockchain_bridge/abis/
 *
 * Run after: npx hardhat compile
 * Usage: node scripts/export_abis.js
 */

const fs = require("fs");
const path = require("path");

const contracts = [
    "ElectionRegistry",
    "VoterTokenManager",
    "VoteLedger",
    "ElectionAudit",
    "ElectionOrchestrator",
];

const outputDir = path.join(__dirname, "..", "blockchain_bridge", "abis");
fs.mkdirSync(outputDir, { recursive: true });

let exported = 0;
let failed = 0;

for (const name of contracts) {
    const artifactPath = path.join(
        __dirname, "..", "artifacts", "contracts",
        `${name}.sol`, `${name}.json`
    );

    if (!fs.existsSync(artifactPath)) {
        console.error(`[ExportABIs] Artifact not found: ${artifactPath}`);
        console.error(`  Run: npx hardhat compile`);
        failed++;
        continue;
    }

    const artifact = JSON.parse(fs.readFileSync(artifactPath, "utf8"));
    const outputPath = path.join(outputDir, `${name}.json`);

    fs.writeFileSync(outputPath, JSON.stringify(artifact.abi, null, 2));
    console.log(`[ExportABIs] Exported ${name} ABI to ${outputPath}`);
    exported++;
}

console.log(`\n[ExportABIs] Done: ${exported} exported, ${failed} failed`);
if (failed > 0) {
    process.exit(1);
}
