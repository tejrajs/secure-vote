// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "./ElectionRegistry.sol";
import "./VoterTokenManager.sol";

/**
 * @title VoteLedger
 * @notice On-chain ledger for sealed vote blocks.
 *
 * Each booth submits sealed blocks. Chain linkage and cross-booth
 * double vote detection are enforced on-chain.
 */
contract VoteLedger {
    // ─── State ─────────────────────────────────────────────────────────────

    ElectionRegistry public immutable registry;
    VoterTokenManager public immutable tokenManager;

    struct BlockRecord {
        string boothId;
        uint256 blockIndex;
        bytes32 blockHash;
        bytes32 previousHash;
        bytes32 merkleRoot;
        bytes sealerSigBytes;
        uint256 submittedAt;
        uint256 voteCount;
    }

    // boothId => blockIndex => BlockRecord
    mapping(string => mapping(uint256 => BlockRecord)) public blocks;

    // boothId => latest block index submitted
    mapping(string => uint256) public latestBlockIndex;

    // boothId => bool (has any block been submitted)
    mapping(string => bool) public boothHasBlocks;

    // voterHash => boothId (cross-booth double vote detection)
    mapping(bytes32 => string) public voterBoothRecord;

    // National vote tally: candidateId_hash => vote count
    mapping(bytes32 => uint256) public candidateTally;

    // ─── Events ────────────────────────────────────────────────────────────

    event BlockSubmitted(
        string indexed boothId,
        uint256 blockIndex,
        bytes32 blockHash,
        bytes32 merkleRoot,
        uint256 voteCount
    );
    event CrossBoothDoubleVoteDetected(
        bytes32 indexed voterHash,
        string boothIdFirst,
        string boothIdSecond
    );
    event ChainIntegrityViolation(
        string indexed boothId,
        uint256 blockIndex,
        string reason
    );

    // ─── Modifiers ─────────────────────────────────────────────────────────

    modifier onlyAuthorizedSealer(string calldata boothId) {
        require(registry.isBoothAuthorized(msg.sender), "Not an authorized sealer");
        string memory callerBoothId = registry.getBoothIdForSealer(msg.sender);
        require(
            keccak256(bytes(callerBoothId)) == keccak256(bytes(boothId)),
            "Sealer does not match booth"
        );
        _;
    }

    modifier electionActive() {
        require(registry.electionStarted(), "Election not started");
        _;
    }

    // ─── Constructor ───────────────────────────────────────────────────────

    constructor(address registryAddress, address tokenManagerAddress) {
        registry = ElectionRegistry(registryAddress);
        tokenManager = VoterTokenManager(tokenManagerAddress);
    }

    // ─── Internal Helpers ──────────────────────────────────────────────────

    /**
     * @dev Validate chain linkage for an incoming block.
     * Extracted to keep submitBlock's stack depth within EVM limits.
     */
    function _checkChainLinkage(
        string calldata boothId,
        uint256 blockIndex,
        bytes32 previousHash
    ) internal {
        if (boothHasBlocks[boothId]) {
            uint256 prevIndex = latestBlockIndex[boothId];
            require(blockIndex == prevIndex + 1, "Non-sequential block index");
            bytes32 prevHash = blocks[boothId][prevIndex].blockHash;
            if (prevHash != previousHash) {
                emit ChainIntegrityViolation(boothId, blockIndex, "Previous hash mismatch");
                revert("Chain integrity violation: previous hash mismatch");
            }
        } else {
            require(blockIndex == 1, "First block must have index 1");
        }
    }

    /**
     * @dev Check voter hashes for cross-booth double votes and record them.
     * Extracted to keep submitBlock's stack depth within EVM limits.
     */
    function _checkAndRecordVoters(
        string calldata boothId,
        bytes32[] calldata voterHashes
    ) internal {
        for (uint256 i = 0; i < voterHashes.length; i++) {
            bytes32 vh = voterHashes[i];
            if (vh == bytes32(0)) continue;

            string memory existingBooth = voterBoothRecord[vh];
            if (bytes(existingBooth).length > 0) {
                if (keccak256(bytes(existingBooth)) != keccak256(bytes(boothId))) {
                    emit CrossBoothDoubleVoteDetected(vh, existingBooth, boothId);
                    revert("Cross-booth double vote detected");
                }
            } else {
                voterBoothRecord[vh] = boothId;
            }
        }
    }

    /**
     * @dev Tally votes and return total vote count.
     * Extracted to keep submitBlock's stack depth within EVM limits.
     */
    function _tallyVotes(
        string[] calldata candidateIds,
        uint256[] calldata candidateVotes
    ) internal returns (uint256 totalVotes) {
        for (uint256 i = 0; i < candidateIds.length; i++) {
            candidateTally[keccak256(bytes(candidateIds[i]))] += candidateVotes[i];
            totalVotes += candidateVotes[i];
        }
    }

    // ─── Block Submission ──────────────────────────────────────────────────

    /**
     * @notice Submit a sealed block from a booth.
     *
     * Validates:
     * - Chain linkage (previous_hash must match last block)
     * - Cross-booth double vote detection
     *
     * @param boothId        The booth submitting the block
     * @param blockIndex     Sequential block index (1-based for real blocks)
     * @param blockHash      SHA-256 hash of the block's canonical JSON
     * @param previousHash   Hash of the previous block
     * @param merkleRoot     Merkle root of all votes in this block
     * @param sealerSigBytes Ed25519 signature from sealer (stored for audit)
     * @param candidateIds   Array of candidate IDs with votes in this block
     * @param candidateVotes Parallel array of vote counts per candidate
     * @param voterHashes    Array of voter hashes to check for cross-booth duplicates
     */
    function submitBlock(
        string calldata boothId,
        uint256 blockIndex,
        bytes32 blockHash,
        bytes32 previousHash,
        bytes32 merkleRoot,
        bytes calldata sealerSigBytes,
        string[] calldata candidateIds,
        uint256[] calldata candidateVotes,
        bytes32[] calldata voterHashes
    ) external electionActive onlyAuthorizedSealer(boothId) {
        require(blockHash != bytes32(0), "Empty block hash");
        require(candidateIds.length == candidateVotes.length, "Array length mismatch");

        _checkChainLinkage(boothId, blockIndex, previousHash);
        _checkAndRecordVoters(boothId, voterHashes);

        uint256 totalVotes = _tallyVotes(candidateIds, candidateVotes);

        blocks[boothId][blockIndex] = BlockRecord({
            boothId: boothId,
            blockIndex: blockIndex,
            blockHash: blockHash,
            previousHash: previousHash,
            merkleRoot: merkleRoot,
            sealerSigBytes: sealerSigBytes,
            submittedAt: block.timestamp,
            voteCount: totalVotes
        });

        latestBlockIndex[boothId] = blockIndex;
        boothHasBlocks[boothId] = true;

        emit BlockSubmitted(boothId, blockIndex, blockHash, merkleRoot, totalVotes);
    }

    // ─── View Functions ────────────────────────────────────────────────────

    function getBlock(
        string calldata boothId,
        uint256 blockIndex
    ) external view returns (BlockRecord memory) {
        return blocks[boothId][blockIndex];
    }

    function getCandidateTally(string calldata candidateId) external view returns (uint256) {
        return candidateTally[keccak256(bytes(candidateId))];
    }

    function getVoterBooth(bytes32 voterHash) external view returns (string memory) {
        return voterBoothRecord[voterHash];
    }
}
