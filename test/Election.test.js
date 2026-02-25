/**
 * test/Election.test.js — Hardhat/Chai tests for all election smart contracts.
 *
 * Tests the full contract lifecycle including:
 * - ElectionRegistry: candidate/booth registration, election start
 * - VoterTokenManager: token issuance, double-issue prevention, burn, expiry
 * - VoteLedger: block submission, wrong sealer, cross-booth double vote, chain integrity
 * - ElectionAudit: dispute lifecycle
 * - ElectionOrchestrator: full lifecycle, challenge window, finalization
 */

const { expect } = require("chai");
const { ethers } = require("hardhat");
const { time } = require("@nomicfoundation/hardhat-network-helpers");

describe("SecureVote Election System", function () {
    let registry, tokenManager, voteLedger, electionAudit, orchestrator;
    let commission, sealer1, sealer2, officer1, voter1, voter2, representative;

    // Helper: bytes32 from string
    const toBytes32 = (str) => ethers.keccak256(ethers.toUtf8Bytes(str));
    const toRawBytes32 = (hex) => "0x" + hex.padEnd(64, "0");

    before(async () => {
        [commission, sealer1, sealer2, officer1, voter1, voter2, representative] =
            await ethers.getSigners();

        // Deploy in order
        const ElectionRegistry = await ethers.getContractFactory("ElectionRegistry");
        registry = await ElectionRegistry.deploy("Test Election", "TEST_2024");
        await registry.waitForDeployment();

        const VoterTokenManager = await ethers.getContractFactory("VoterTokenManager");
        tokenManager = await VoterTokenManager.deploy(await registry.getAddress());
        await tokenManager.waitForDeployment();

        const VoteLedger = await ethers.getContractFactory("VoteLedger");
        voteLedger = await VoteLedger.deploy(
            await registry.getAddress(),
            await tokenManager.getAddress()
        );
        await voteLedger.waitForDeployment();

        const ElectionAudit = await ethers.getContractFactory("ElectionAudit");
        electionAudit = await ElectionAudit.deploy(
            await registry.getAddress(),
            await voteLedger.getAddress()
        );
        await electionAudit.waitForDeployment();

        const ElectionOrchestrator = await ethers.getContractFactory("ElectionOrchestrator");
        orchestrator = await ElectionOrchestrator.deploy(
            await registry.getAddress(),
            await tokenManager.getAddress(),
            await voteLedger.getAddress(),
            await electionAudit.getAddress()
        );
        await orchestrator.waitForDeployment();
    });

    // ─── ElectionRegistry ────────────────────────────────────────────────────
    describe("ElectionRegistry", function () {
        it("Should set commission as deployer", async () => {
            expect(await registry.electionCommission()).to.equal(commission.address);
        });

        it("Should register a candidate", async () => {
            await registry.registerCandidate("C001", "Alice Johnson", "Party A");
            const c = await registry.candidates("C001");
            expect(c.exists).to.be.true;
            expect(c.name).to.equal("Alice Johnson");
        });

        it("Should register a second candidate", async () => {
            await registry.registerCandidate("C002", "Bob Smith", "Party B");
            const c = await registry.candidates("C002");
            expect(c.exists).to.be.true;
        });

        it("Should reject duplicate candidate", async () => {
            await expect(
                registry.registerCandidate("C001", "Duplicate", "Party X")
            ).to.be.revertedWith("Candidate already registered");
        });

        it("Should register a booth", async () => {
            const edPubKey = ethers.randomBytes(32);
            await registry.registerBooth(
                "BOOTH_1", "City Hall", "Mumbai",
                sealer1.address, edPubKey
            );
            expect(await registry.isBoothAuthorized(sealer1.address)).to.be.true;
        });

        it("Should register a second booth", async () => {
            const edPubKey = ethers.randomBytes(32);
            await registry.registerBooth(
                "BOOTH_2", "Library", "Pune",
                sealer2.address, edPubKey
            );
            expect(await registry.isBoothAuthorized(sealer2.address)).to.be.true;
        });

        it("Should register an officer", async () => {
            const officerKey = ethers.randomBytes(32);
            await registry.registerOfficer("OFF001", "Officer One", officerKey);
        });

        it("Should start election with 2+ candidates and 1+ booth", async () => {
            await registry.startElection(86400); // 24 hours
            expect(await registry.electionStarted()).to.be.true;
        });

        it("Should reject candidate registration after election starts", async () => {
            await expect(
                registry.registerCandidate("C003", "Carol", "Party C")
            ).to.be.revertedWith("Election already started");
        });

        it("Should reject non-commission calls", async () => {
            await expect(
                registry.connect(voter1).closeElection()
            ).to.be.revertedWith("Not election commission");
        });
    });

    // ─── VoterTokenManager ───────────────────────────────────────────────────
    describe("VoterTokenManager", function () {
        const tokenHash1 = toBytes32("token_secret_1");
        const voterHash1 = toBytes32("voter_id_1_salt");
        const tokenHash2 = toBytes32("token_secret_2");
        const voterHash2 = toBytes32("voter_id_2_salt");

        it("Should issue a token during active election", async () => {
            await tokenManager.issueToken(tokenHash1, voterHash1);
            expect(await tokenManager.isTokenValid(tokenHash1)).to.be.true;
        });

        it("Should reject duplicate token issuance (same token hash)", async () => {
            await expect(
                tokenManager.issueToken(tokenHash1, toBytes32("other_voter"))
            ).to.be.revertedWith("Token already issued");
        });

        it("Should reject duplicate issuance for same voter", async () => {
            await expect(
                tokenManager.issueToken(toBytes32("other_token"), voterHash1)
            ).to.be.revertedWith("Voter already has token");
        });

        it("Should consume a token and return voter hash", async () => {
            const tx = await tokenManager.consumeToken(tokenHash1, "BOOTH_1");
            const receipt = await tx.wait();
            // Token should now be invalid
            expect(await tokenManager.isTokenValid(tokenHash1)).to.be.false;
        });

        it("Should reject token re-use after consumption", async () => {
            await expect(
                tokenManager.consumeToken(tokenHash1, "BOOTH_1")
            ).to.be.revertedWith("Token already used");
        });

        it("Should issue second token", async () => {
            await tokenManager.issueToken(tokenHash2, voterHash2);
        });

        it("Should reject expired token", async () => {
            // Fast-forward time past expiry (1800 seconds)
            await time.increase(1801);
            await expect(
                tokenManager.consumeToken(tokenHash2, "BOOTH_1")
            ).to.be.revertedWith("Token expired");
        });
    });

    // ─── VoteLedger ──────────────────────────────────────────────────────────
    describe("VoteLedger", function () {
        const makeBlockHash = (idx) => ethers.keccak256(
            ethers.toUtf8Bytes(`block_${idx}`)
        );
        const genesisHash = ethers.keccak256(ethers.toUtf8Bytes("genesis"));

        let block1Hash;

        it("Should reject block from non-sealer", async () => {
            const bh = makeBlockHash(1);
            await expect(
                voteLedger.connect(voter1).submitBlock(
                    "BOOTH_1", 1, bh, genesisHash,
                    ethers.keccak256(ethers.toUtf8Bytes("merkle")),
                    "0x",
                    ["C001"], [3],
                    [toBytes32("vh1"), toBytes32("vh2"), toBytes32("vh3")]
                )
            ).to.be.revertedWith("Not an authorized sealer");
        });

        it("Should reject block if sealer/booth mismatch", async () => {
            const bh = makeBlockHash(1);
            await expect(
                voteLedger.connect(sealer1).submitBlock(
                    "BOOTH_2", 1, bh, genesisHash,
                    ethers.keccak256(ethers.toUtf8Bytes("merkle")),
                    "0x",
                    ["C001"], [3],
                    []
                )
            ).to.be.revertedWith("Sealer does not match booth");
        });

        it("Should accept first block from booth 1", async () => {
            block1Hash = makeBlockHash(1);
            const voterHashes = [
                toBytes32("voter_A_booth1"),
                toBytes32("voter_B_booth1"),
                toBytes32("voter_C_booth1"),
            ];
            await voteLedger.connect(sealer1).submitBlock(
                "BOOTH_1", 1, block1Hash, genesisHash,
                ethers.keccak256(ethers.toUtf8Bytes("merkle1")),
                "0x",
                ["C001", "C002"], [2, 1],
                voterHashes
            );
            const tally = await voteLedger.getCandidateTally("C001");
            expect(tally).to.equal(2n);
        });

        it("Should reject block with wrong previous hash", async () => {
            const wrongPrev = ethers.keccak256(ethers.toUtf8Bytes("wrong_prev"));
            const bh = makeBlockHash(2);
            await expect(
                voteLedger.connect(sealer1).submitBlock(
                    "BOOTH_1", 2, bh, wrongPrev,
                    ethers.keccak256(ethers.toUtf8Bytes("merkle2")),
                    "0x",
                    ["C001"], [1],
                    []
                )
            ).to.be.revertedWith("Chain integrity violation: previous hash mismatch");
        });

        it("Should detect cross-booth double vote", async () => {
            // voter_A_booth1 already voted in BOOTH_1 — try from BOOTH_2
            const crossVoterHash = toBytes32("voter_A_booth1");
            const bh = makeBlockHash(1);
            const prevB2 = ethers.keccak256(ethers.toUtf8Bytes("genesis_b2"));
            await expect(
                voteLedger.connect(sealer2).submitBlock(
                    "BOOTH_2", 1, bh, prevB2,
                    ethers.keccak256(ethers.toUtf8Bytes("merkle_b2")),
                    "0x",
                    ["C001"], [1],
                    [crossVoterHash]
                )
            ).to.be.revertedWith("Cross-booth double vote detected");
        });

        it("Should accept second block with correct previous hash", async () => {
            const block2Hash = makeBlockHash(2);
            await voteLedger.connect(sealer1).submitBlock(
                "BOOTH_1", 2, block2Hash, block1Hash,
                ethers.keccak256(ethers.toUtf8Bytes("merkle2")),
                "0x",
                ["C002"], [2],
                [toBytes32("voter_D_booth1"), toBytes32("voter_E_booth1")]
            );
            const tally = await voteLedger.getCandidateTally("C002");
            expect(tally).to.equal(3n); // 1 from block1 + 2 from block2
        });
    });

    // ─── ElectionAudit ───────────────────────────────────────────────────────
    describe("ElectionAudit", function () {
        it("Should allow anyone to raise a dispute", async () => {
            await electionAudit.connect(representative).raiseDispute(
                "Suspicious block hash", "BOOTH_1", 1
            );
            expect(await electionAudit.getOpenDisputeCount()).to.equal(1n);
        });

        it("Should allow commission to resolve dispute", async () => {
            await electionAudit.resolveDispute(0, "Verified — hash correct");
            const d = await electionAudit.getDispute(0);
            expect(d.status).to.equal(1); // RESOLVED
            expect(await electionAudit.getOpenDisputeCount()).to.equal(0n);
        });

        it("Should allow raising and dismissing a dispute", async () => {
            await electionAudit.connect(voter1).raiseDispute(
                "Test dispute", "BOOTH_1", 1
            );
            await electionAudit.dismissDispute(1, "Not credible — dismissed");
            const d = await electionAudit.getDispute(1);
            expect(d.status).to.equal(2); // DISMISSED
        });

        it("Should count open disputes correctly", async () => {
            await electionAudit.connect(voter1).raiseDispute(
                "Open dispute", "BOOTH_2", 1
            );
            expect(await electionAudit.getOpenDisputeCount()).to.equal(1n);
        });
    });

    // ─── ElectionOrchestrator ─────────────────────────────────────────────────
    describe("ElectionOrchestrator", function () {
        it("Should reject result declaration with open disputes", async () => {
            // Close election first
            await registry.closeElection();
            expect(await registry.electionClosed()).to.be.true;

            await expect(
                orchestrator.declareResults("C001")
            ).to.be.revertedWith("Open disputes exist");
        });

        it("Should allow declaration after all disputes resolved", async () => {
            // Dismiss the open dispute (dispute id 2)
            await electionAudit.dismissDispute(2, "Resolved");

            await orchestrator.declareResults("C001");
            const status = await orchestrator.getElectionStatus();
            expect(status[2]).to.equal(1n); // DECLARED
            expect(status[3]).to.equal("C001");
        });

        it("Should allow challenge within window", async () => {
            await orchestrator.connect(representative).challengeResults();
            const status = await orchestrator.getElectionStatus();
            expect(status[2]).to.equal(2n); // CHALLENGED
        });

        it("Should allow redeclaration after challenge resolution", async () => {
            await orchestrator.redeclareResults("C001");
            const status = await orchestrator.getElectionStatus();
            expect(status[2]).to.equal(1n); // DECLARED again
        });

        it("Should reject finalization before challenge window closes", async () => {
            await expect(
                orchestrator.finalizeResults()
            ).to.be.revertedWith("Challenge window not yet closed");
        });

        it("Should allow finalization after 48h challenge window", async () => {
            await time.increase(48 * 3600 + 1);
            await orchestrator.finalizeResults();
            const status = await orchestrator.getElectionStatus();
            expect(status[2]).to.equal(3n); // FINALIZED
            expect(status[4]).to.be.true; // resultsFinalized
        });
    });
});
