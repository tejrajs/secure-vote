// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "./ElectionRegistry.sol";
import "./VoteLedger.sol";

/**
 * @title ElectionAudit
 * @notice Dispute and audit system for the election.
 *
 * Representatives can raise disputes. The commission resolves or dismisses them.
 * Result declaration is blocked if any dispute is open.
 *
 * Dispute lifecycle: OPEN → RESOLVED | DISMISSED
 */
contract ElectionAudit {
    // ─── State ─────────────────────────────────────────────────────────────

    ElectionRegistry public immutable registry;
    VoteLedger public immutable voteLedger;

    enum DisputeStatus { OPEN, RESOLVED, DISMISSED }

    struct Dispute {
        uint256 id;
        address raisedBy;
        string description;
        string boothId;
        uint256 blockIndex;
        DisputeStatus status;
        uint256 raisedAt;
        uint256 resolvedAt;
        string resolution;
    }

    uint256 public nextDisputeId;
    mapping(uint256 => Dispute) public disputes;
    uint256[] public disputeIds;

    // ─── Events ────────────────────────────────────────────────────────────

    event DisputeRaised(
        uint256 indexed disputeId,
        address indexed raisedBy,
        string boothId,
        uint256 blockIndex,
        string description
    );
    event DisputeResolved(uint256 indexed disputeId, string resolution);
    event DisputeDismissed(uint256 indexed disputeId, string reason);

    // ─── Modifiers ─────────────────────────────────────────────────────────

    modifier onlyCommission() {
        require(
            msg.sender == registry.electionCommission(),
            "Not election commission"
        );
        _;
    }

    // ─── Constructor ───────────────────────────────────────────────────────

    constructor(address registryAddress, address voteLedgerAddress) {
        registry = ElectionRegistry(registryAddress);
        voteLedger = VoteLedger(voteLedgerAddress);
    }

    // ─── Dispute Functions ─────────────────────────────────────────────────

    /**
     * @notice Raise a dispute. Anyone can raise a dispute post-election.
     */
    function raiseDispute(
        string calldata description,
        string calldata boothId,
        uint256 blockIndex
    ) external returns (uint256 disputeId) {
        disputeId = nextDisputeId++;
        disputes[disputeId] = Dispute({
            id: disputeId,
            raisedBy: msg.sender,
            description: description,
            boothId: boothId,
            blockIndex: blockIndex,
            status: DisputeStatus.OPEN,
            raisedAt: block.timestamp,
            resolvedAt: 0,
            resolution: ""
        });
        disputeIds.push(disputeId);
        emit DisputeRaised(disputeId, msg.sender, boothId, blockIndex, description);
    }

    /**
     * @notice Commission resolves a dispute (confirms valid issue found).
     */
    function resolveDispute(
        uint256 disputeId,
        string calldata resolution
    ) external onlyCommission {
        Dispute storage d = disputes[disputeId];
        require(d.raisedAt != 0, "Dispute not found");
        require(d.status == DisputeStatus.OPEN, "Dispute not open");

        d.status = DisputeStatus.RESOLVED;
        d.resolvedAt = block.timestamp;
        d.resolution = resolution;
        emit DisputeResolved(disputeId, resolution);
    }

    /**
     * @notice Commission dismisses a dispute (finds no valid issue).
     */
    function dismissDispute(
        uint256 disputeId,
        string calldata reason
    ) external onlyCommission {
        Dispute storage d = disputes[disputeId];
        require(d.raisedAt != 0, "Dispute not found");
        require(d.status == DisputeStatus.OPEN, "Dispute not open");

        d.status = DisputeStatus.DISMISSED;
        d.resolvedAt = block.timestamp;
        d.resolution = reason;
        emit DisputeDismissed(disputeId, reason);
    }

    // ─── View Functions ────────────────────────────────────────────────────

    function getOpenDisputeCount() public view returns (uint256 count) {
        for (uint256 i = 0; i < disputeIds.length; i++) {
            if (disputes[disputeIds[i]].status == DisputeStatus.OPEN) {
                count++;
            }
        }
    }

    function getDispute(uint256 disputeId) external view returns (Dispute memory) {
        return disputes[disputeId];
    }

    function getTotalDisputeCount() external view returns (uint256) {
        return disputeIds.length;
    }
}
