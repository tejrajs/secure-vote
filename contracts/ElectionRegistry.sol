// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/Ownable.sol";

/**
 * @title ElectionRegistry
 * @notice Manages candidates, booths, and officers for an election.
 *         Deployed first; all other contracts reference this address.
 */
contract ElectionRegistry is Ownable {
    // ─── State ─────────────────────────────────────────────────────────────

    address public immutable electionCommission;
    string public electionName;
    string public electionId;
    bool public electionStarted;
    bool public electionClosed;
    uint256 public startTime;
    uint256 public endTime;

    struct Candidate {
        string id;
        string name;
        string party;
        bool exists;
    }

    struct Booth {
        string id;
        string name;
        string location;
        address sealerAddress;
        bytes sealerPubKeyEd25519;  // raw Ed25519 public key bytes
        bool exists;
        bool active;
    }

    struct Officer {
        string id;
        string name;
        bytes pubKeyEd25519;
        bool exists;
        bool active;
    }

    mapping(string => Candidate) public candidates;
    string[] public candidateIds;

    mapping(string => Booth) public booths;
    string[] public boothIds;

    mapping(address => string) public addressToBoothId;

    mapping(string => Officer) public officers;
    string[] public officerIds;

    // ─── Events ────────────────────────────────────────────────────────────

    event CandidateRegistered(string indexed candidateId, string name, string party);
    event BoothRegistered(string indexed boothId, string name, address sealerAddress);
    event OfficerRegistered(string indexed officerId, string name);
    event ElectionStarted(uint256 startTime, uint256 endTime);
    event ElectionClosed(uint256 closedAt);

    // ─── Modifiers ─────────────────────────────────────────────────────────

    modifier onlyCommission() {
        require(msg.sender == electionCommission, "Not election commission");
        _;
    }

    modifier notStarted() {
        require(!electionStarted, "Election already started");
        _;
    }

    modifier isActive() {
        require(electionStarted && !electionClosed, "Election not active");
        require(block.timestamp <= endTime, "Election time expired");
        _;
    }

    // ─── Constructor ───────────────────────────────────────────────────────

    constructor(string memory _electionName, string memory _electionId) Ownable(msg.sender) {
        electionCommission = msg.sender;
        electionName = _electionName;
        electionId = _electionId;
    }

    // ─── Registration Functions ────────────────────────────────────────────

    /**
     * @notice Register a candidate. Only commission, before election starts.
     */
    function registerCandidate(
        string calldata id,
        string calldata name,
        string calldata party
    ) external onlyCommission notStarted {
        require(!candidates[id].exists, "Candidate already registered");
        require(bytes(id).length > 0, "Empty candidate ID");

        candidates[id] = Candidate({
            id: id,
            name: name,
            party: party,
            exists: true
        });
        candidateIds.push(id);
        emit CandidateRegistered(id, name, party);
    }

    /**
     * @notice Register a voting booth with its sealer key.
     */
    function registerBooth(
        string calldata id,
        string calldata name,
        string calldata location,
        address sealerAddress,
        bytes calldata sealerPubKeyEd25519
    ) external onlyCommission notStarted {
        require(!booths[id].exists, "Booth already registered");
        require(sealerAddress != address(0), "Zero sealer address");

        booths[id] = Booth({
            id: id,
            name: name,
            location: location,
            sealerAddress: sealerAddress,
            sealerPubKeyEd25519: sealerPubKeyEd25519,
            exists: true,
            active: true
        });
        boothIds.push(id);
        addressToBoothId[sealerAddress] = id;
        emit BoothRegistered(id, name, sealerAddress);
    }

    /**
     * @notice Register a poll officer.
     */
    function registerOfficer(
        string calldata id,
        string calldata name,
        bytes calldata pubKeyEd25519
    ) external onlyCommission notStarted {
        require(!officers[id].exists, "Officer already registered");

        officers[id] = Officer({
            id: id,
            name: name,
            pubKeyEd25519: pubKeyEd25519,
            exists: true,
            active: true
        });
        officerIds.push(id);
        emit OfficerRegistered(id, name);
    }

    /**
     * @notice Start the election. Requires at least 2 candidates and 1 booth.
     */
    function startElection(uint256 durationSeconds) external onlyCommission notStarted {
        require(candidateIds.length >= 2, "Need at least 2 candidates");
        require(boothIds.length >= 1, "Need at least 1 booth");
        require(durationSeconds > 0, "Duration must be positive");

        electionStarted = true;
        startTime = block.timestamp;
        endTime = block.timestamp + durationSeconds;
        emit ElectionStarted(startTime, endTime);
    }

    /**
     * @notice Close the election.
     */
    function closeElection() external onlyCommission {
        require(electionStarted, "Election not started");
        require(!electionClosed, "Already closed");
        electionClosed = true;
        emit ElectionClosed(block.timestamp);
    }

    // ─── View Functions ────────────────────────────────────────────────────

    function getCandidateCount() external view returns (uint256) {
        return candidateIds.length;
    }

    function getBoothCount() external view returns (uint256) {
        return boothIds.length;
    }

    function isBoothAuthorized(address sealerAddress) external view returns (bool) {
        string memory boothId = addressToBoothId[sealerAddress];
        return booths[boothId].active;
    }

    function getBoothIdForSealer(address sealerAddress) external view returns (string memory) {
        return addressToBoothId[sealerAddress];
    }

    function candidateExists(string calldata id) external view returns (bool) {
        return candidates[id].exists;
    }
}
