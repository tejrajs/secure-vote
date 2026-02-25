// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "./ElectionRegistry.sol";

/**
 * @title VoterTokenManager
 * @notice On-chain one-time voter token lifecycle.
 *
 * Officers issue tokens (by hash), voters burn them when voting.
 * Prevents double-issuance per voter and double-use per token.
 */
contract VoterTokenManager {
    // ─── State ─────────────────────────────────────────────────────────────

    ElectionRegistry public immutable registry;

    uint256 public constant TOKEN_EXPIRY_SECONDS = 1800; // 30 minutes

    struct Token {
        bytes32 tokenHash;
        bytes32 voterHash;
        address issuedBy;
        string officerId;
        uint256 issuedAt;
        uint256 expiresAt;
        bool used;
        string usedAtBooth;
        uint256 usedAt;
    }

    // tokenHash => Token
    mapping(bytes32 => Token) public tokens;

    // voterHash => tokenHash (prevents duplicate issuance per voter)
    mapping(bytes32 => bytes32) public voterToToken;

    // ─── Events ────────────────────────────────────────────────────────────

    event TokenIssued(bytes32 indexed tokenHash, bytes32 indexed voterHash, string officerId);
    event TokenConsumed(bytes32 indexed tokenHash, bytes32 indexed voterHash, string boothId);

    // ─── Modifiers ─────────────────────────────────────────────────────────

    modifier onlyOfficer() {
        // Any active officer can issue tokens during active election
        require(registry.electionStarted() && !registry.electionClosed(), "Election not active");
        require(block.timestamp <= registry.endTime(), "Election time expired");
        _;
    }

    modifier electionActive() {
        require(registry.electionStarted() && !registry.electionClosed(), "Election not active");
        require(block.timestamp <= registry.endTime(), "Election time expired");
        _;
    }

    // ─── Constructor ───────────────────────────────────────────────────────

    constructor(address registryAddress) {
        registry = ElectionRegistry(registryAddress);
    }

    // ─── Token Functions ───────────────────────────────────────────────────

    /**
     * @notice Issue a one-time token for a voter.
     * @param tokenHash keccak256 of the raw token string
     * @param voterHash keccak256 of salt:voterId
     */
    function issueToken(
        bytes32 tokenHash,
        bytes32 voterHash
    ) external onlyOfficer {
        require(tokenHash != bytes32(0), "Empty token hash");
        require(voterHash != bytes32(0), "Empty voter hash");
        require(tokens[tokenHash].issuedAt == 0, "Token already issued");
        require(voterToToken[voterHash] == bytes32(0), "Voter already has token");

        uint256 issuedAt = block.timestamp;
        tokens[tokenHash] = Token({
            tokenHash: tokenHash,
            voterHash: voterHash,
            issuedBy: msg.sender,
            officerId: "",  // Off-chain officer ID not stored on-chain
            issuedAt: issuedAt,
            expiresAt: issuedAt + TOKEN_EXPIRY_SECONDS,
            used: false,
            usedAtBooth: "",
            usedAt: 0
        });
        voterToToken[voterHash] = tokenHash;

        emit TokenIssued(tokenHash, voterHash, "");
    }

    /**
     * @notice Consume a token atomically. Returns voterHash.
     * @param tokenHash keccak256 of the raw token
     * @param boothId The booth consuming the token
     */
    function consumeToken(
        bytes32 tokenHash,
        string calldata boothId
    ) external electionActive returns (bytes32 voterHash) {
        Token storage token = tokens[tokenHash];
        require(token.issuedAt != 0, "Token not found");
        require(!token.used, "Token already used");
        require(block.timestamp <= token.expiresAt, "Token expired");

        token.used = true;
        token.usedAtBooth = boothId;
        token.usedAt = block.timestamp;

        voterHash = token.voterHash;
        emit TokenConsumed(tokenHash, voterHash, boothId);
    }

    // ─── View Functions ────────────────────────────────────────────────────

    function isTokenValid(bytes32 tokenHash) external view returns (bool) {
        Token storage token = tokens[tokenHash];
        return (
            token.issuedAt != 0 &&
            !token.used &&
            block.timestamp <= token.expiresAt
        );
    }

    function hasVoterToken(bytes32 voterHash) external view returns (bool) {
        return voterToToken[voterHash] != bytes32(0);
    }
}
