// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "./ElectionRegistry.sol";
import "./VoterTokenManager.sol";
import "./VoteLedger.sol";
import "./ElectionAudit.sol";

/**
 * @title ElectionOrchestrator
 * @notice Unified view and result declaration for the election.
 *
 * Result flow:
 *   closeElection() (via Registry)
 *     → declareResults(winnerId)  — commission, requires no open disputes
 *       → 48h CHALLENGE_WINDOW opens
 *       → challengeResults()     — representative can challenge within window
 *     → finalizeResults()        — callable by anyone after window closes + no disputes
 */
contract ElectionOrchestrator {
    // ─── State ─────────────────────────────────────────────────────────────

    ElectionRegistry public immutable registry;
    VoterTokenManager public immutable tokenManager;
    VoteLedger public immutable voteLedger;
    ElectionAudit public immutable electionAudit;

    uint256 public constant CHALLENGE_WINDOW = 48 hours;

    enum ResultState { NONE, DECLARED, CHALLENGED, FINALIZED }

    ResultState public resultState;
    string public declaredWinnerId;
    uint256 public declaredAt;
    address public challengedBy;
    uint256 public challengedAt;
    bool public resultsFinalized;

    // ─── Events ────────────────────────────────────────────────────────────

    event ResultsDeclared(string winnerId, uint256 declaredAt);
    event ResultsChallenged(address indexed challenger, uint256 challengedAt);
    event ResultsFinalized(string winnerId, uint256 finalizedAt);

    // ─── Modifiers ─────────────────────────────────────────────────────────

    modifier onlyCommission() {
        require(
            msg.sender == registry.electionCommission(),
            "Not election commission"
        );
        _;
    }

    // ─── Constructor ───────────────────────────────────────────────────────

    constructor(
        address registryAddr,
        address tokenMgrAddr,
        address ledgerAddr,
        address auditAddr
    ) {
        registry = ElectionRegistry(registryAddr);
        tokenManager = VoterTokenManager(tokenMgrAddr);
        voteLedger = VoteLedger(ledgerAddr);
        electionAudit = ElectionAudit(auditAddr);
    }

    // ─── Result Functions ──────────────────────────────────────────────────

    /**
     * @notice Commission declares results. Requires election closed and no open disputes.
     */
    function declareResults(string calldata winnerId) external onlyCommission {
        require(registry.electionClosed(), "Election not closed");
        require(resultState == ResultState.NONE, "Results already declared");
        require(electionAudit.getOpenDisputeCount() == 0, "Open disputes exist");
        require(registry.candidateExists(winnerId), "Winner not a registered candidate");

        declaredWinnerId = winnerId;
        declaredAt = block.timestamp;
        resultState = ResultState.DECLARED;

        emit ResultsDeclared(winnerId, declaredAt);
    }

    /**
     * @notice Any representative challenges the results within the 48h window.
     */
    function challengeResults() external {
        require(resultState == ResultState.DECLARED, "Results not in declared state");
        require(block.timestamp <= declaredAt + CHALLENGE_WINDOW, "Challenge window closed");

        challengedBy = msg.sender;
        challengedAt = block.timestamp;
        resultState = ResultState.CHALLENGED;

        emit ResultsChallenged(msg.sender, challengedAt);
    }

    /**
     * @notice Commission re-declares after a challenge and resolution.
     */
    function redeclareResults(string calldata winnerId) external onlyCommission {
        require(resultState == ResultState.CHALLENGED, "Not in challenged state");
        require(electionAudit.getOpenDisputeCount() == 0, "Open disputes still exist");

        declaredWinnerId = winnerId;
        declaredAt = block.timestamp;
        challengedBy = address(0);
        challengedAt = 0;
        resultState = ResultState.DECLARED;

        emit ResultsDeclared(winnerId, declaredAt);
    }

    /**
     * @notice Finalize results — callable by anyone after challenge window + no disputes.
     */
    function finalizeResults() external {
        require(resultState == ResultState.DECLARED, "Results not declared or challenged");
        require(
            block.timestamp > declaredAt + CHALLENGE_WINDOW,
            "Challenge window not yet closed"
        );
        require(electionAudit.getOpenDisputeCount() == 0, "Open disputes exist");

        resultsFinalized = true;
        resultState = ResultState.FINALIZED;

        emit ResultsFinalized(declaredWinnerId, block.timestamp);
    }

    // ─── View Functions ────────────────────────────────────────────────────

    function getElectionStatus() external view returns (
        bool started,
        bool closed,
        ResultState state,
        string memory winnerId,
        bool finalized,
        uint256 openDisputes
    ) {
        return (
            registry.electionStarted(),
            registry.electionClosed(),
            resultState,
            declaredWinnerId,
            resultsFinalized,
            electionAudit.getOpenDisputeCount()
        );
    }

    function getChallengeWindowEnd() external view returns (uint256) {
        if (resultState == ResultState.NONE || resultState == ResultState.FINALIZED) {
            return 0;
        }
        return declaredAt + CHALLENGE_WINDOW;
    }

    function isChallengeWindowOpen() external view returns (bool) {
        return (
            resultState == ResultState.DECLARED &&
            block.timestamp <= declaredAt + CHALLENGE_WINDOW
        );
    }
}
