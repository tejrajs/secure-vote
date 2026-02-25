/**
 * scripts/deploy.js — Hardhat deployment script for all election contracts.
 *
 * Deploys in the order specified in the PRD:
 * 1. ElectionRegistry
 * 2. VoterTokenManager
 * 3. VoteLedger
 * 4. ElectionAudit
 * 5. ElectionOrchestrator
 *
 * Usage: npx hardhat run scripts/deploy.js --network localhost
 */

const { ethers } = require("hardhat");

async function main() {
    const [deployer] = await ethers.getSigners();
    console.log("Deploying contracts with account:", deployer.address);
    console.log("Account balance:", (await ethers.provider.getBalance(deployer.address)).toString());

    // 1. ElectionRegistry
    console.log("\n[1/5] Deploying ElectionRegistry...");
    const ElectionRegistry = await ethers.getContractFactory("ElectionRegistry");
    const registry = await ElectionRegistry.deploy(
        "General Election 2024",
        "ELECTION_2024_001"
    );
    await registry.waitForDeployment();
    const registryAddress = await registry.getAddress();
    console.log("  ElectionRegistry deployed:", registryAddress);

    // 2. VoterTokenManager
    console.log("\n[2/5] Deploying VoterTokenManager...");
    const VoterTokenManager = await ethers.getContractFactory("VoterTokenManager");
    const tokenManager = await VoterTokenManager.deploy(registryAddress);
    await tokenManager.waitForDeployment();
    const tokenManagerAddress = await tokenManager.getAddress();
    console.log("  VoterTokenManager deployed:", tokenManagerAddress);

    // 3. VoteLedger
    console.log("\n[3/5] Deploying VoteLedger...");
    const VoteLedger = await ethers.getContractFactory("VoteLedger");
    const voteLedger = await VoteLedger.deploy(registryAddress, tokenManagerAddress);
    await voteLedger.waitForDeployment();
    const voteLedgerAddress = await voteLedger.getAddress();
    console.log("  VoteLedger deployed:", voteLedgerAddress);

    // 4. ElectionAudit
    console.log("\n[4/5] Deploying ElectionAudit...");
    const ElectionAudit = await ethers.getContractFactory("ElectionAudit");
    const electionAudit = await ElectionAudit.deploy(registryAddress, voteLedgerAddress);
    await electionAudit.waitForDeployment();
    const electionAuditAddress = await electionAudit.getAddress();
    console.log("  ElectionAudit deployed:", electionAuditAddress);

    // 5. ElectionOrchestrator
    console.log("\n[5/5] Deploying ElectionOrchestrator...");
    const ElectionOrchestrator = await ethers.getContractFactory("ElectionOrchestrator");
    const orchestrator = await ElectionOrchestrator.deploy(
        registryAddress,
        tokenManagerAddress,
        voteLedgerAddress,
        electionAuditAddress
    );
    await orchestrator.waitForDeployment();
    const orchestratorAddress = await orchestrator.getAddress();
    console.log("  ElectionOrchestrator deployed:", orchestratorAddress);

    // Print summary
    console.log("\n" + "=".repeat(60));
    console.log("DEPLOYMENT COMPLETE — Update config.py with these addresses:");
    console.log("=".repeat(60));
    const addresses = {
        registry: registryAddress,
        tokenManager: tokenManagerAddress,
        voteLedger: voteLedgerAddress,
        electionAudit: electionAuditAddress,
        orchestrator: orchestratorAddress,
    };
    console.log(JSON.stringify(addresses, null, 2));
    console.log("=".repeat(60));

    // Save to deployment file
    const fs = require("fs");
    fs.writeFileSync(
        "data/deployed_addresses.json",
        JSON.stringify({
            network: hre.network.name,
            deployer: deployer.address,
            addresses,
            deployedAt: new Date().toISOString(),
        }, null, 2)
    );
    console.log("\nAddresses saved to data/deployed_addresses.json");
}

main()
    .then(() => process.exit(0))
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
