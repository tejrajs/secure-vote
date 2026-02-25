"""
blockchain_bridge/web3_bridge.py — Python ↔ Ethereum smart contract bridge.

Submits sealed blocks to the on-chain VoteLedger.
Requires ETH_ENABLED = True and valid contract addresses in config.
"""

import os
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class Web3Bridge:
    """
    Bridges the Python local server to Ethereum smart contracts.

    When ETH_ENABLED is False, all methods are no-ops that return mock results.
    """

    def __init__(
        self,
        rpc_url: str,
        private_key: str,
        contract_addresses: dict,
        abi_dir: str = "blockchain_bridge/abis",
        enabled: bool = False,
    ):
        self._enabled = enabled
        self._w3 = None
        self._account = None
        self._contracts = {}

        if enabled:
            self._setup_web3(rpc_url, private_key, contract_addresses, abi_dir)

    def _setup_web3(
        self,
        rpc_url: str,
        private_key: str,
        contract_addresses: dict,
        abi_dir: str,
    ):
        try:
            from web3 import Web3
            from eth_account import Account

            self._w3 = Web3(Web3.HTTPProvider(rpc_url))
            if not self._w3.is_connected():
                raise ConnectionError(f"Cannot connect to Ethereum node at {rpc_url}")

            self._account = Account.from_key(private_key)
            logger.info(f"[Web3Bridge] Connected to {rpc_url}, account: {self._account.address}")

            # Load contract ABIs and instances
            contract_names = [
                "ElectionRegistry",
                "VoterTokenManager",
                "VoteLedger",
                "ElectionAudit",
                "ElectionOrchestrator",
            ]
            key_map = {
                "ElectionRegistry": "registry",
                "VoterTokenManager": "tokenManager",
                "VoteLedger": "voteLedger",
                "ElectionAudit": "electionAudit",
                "ElectionOrchestrator": "orchestrator",
            }

            for name in contract_names:
                abi_path = os.path.join(abi_dir, f"{name}.json")
                if not os.path.exists(abi_path):
                    logger.warning(f"[Web3Bridge] ABI not found: {abi_path}")
                    continue
                with open(abi_path) as f:
                    abi = json.load(f)
                addr_key = key_map[name]
                addr = contract_addresses.get(addr_key, "")
                if not addr:
                    logger.warning(f"[Web3Bridge] No address for {name}")
                    continue
                self._contracts[name] = self._w3.eth.contract(
                    address=Web3.to_checksum_address(addr),
                    abi=abi,
                )
                logger.info(f"[Web3Bridge] Loaded {name} at {addr[:10]}...")

        except ImportError:
            logger.warning("[Web3Bridge] web3 not installed — bridge disabled")
            self._enabled = False
        except Exception as e:
            logger.error(f"[Web3Bridge] Setup failed: {e}")
            self._enabled = False

    def _send_tx(self, fn) -> Optional[str]:
        """Build and send a transaction. Returns tx hash or None."""
        try:
            tx = fn.build_transaction({
                "from": self._account.address,
                "nonce": self._w3.eth.get_transaction_count(self._account.address),
                "gas": 500000,
                "gasPrice": self._w3.eth.gas_price,
            })
            signed = self._w3.eth.account.sign_transaction(tx, private_key=self._account.key)
            tx_hash = self._w3.eth.send_raw_transaction(signed.rawTransaction)
            receipt = self._w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
            logger.info(f"[Web3Bridge] TX confirmed: {tx_hash.hex()} block {receipt['blockNumber']}")
            return tx_hash.hex()
        except Exception as e:
            logger.error(f"[Web3Bridge] TX failed: {e}")
            return None

    def submit_block(
        self,
        booth_id: str,
        block: dict,
        candidate_tally: dict,
    ) -> dict:
        """
        Submit a sealed block to VoteLedger on-chain.

        block: full block dict with votes, hashes, sigs
        candidate_tally: {candidate_id: vote_count} for this block only
        Returns {submitted: bool, tx_hash?: str, error?: str}
        """
        if not self._enabled:
            logger.debug("[Web3Bridge] ETH disabled — skipping block submission")
            return {"submitted": False, "reason": "ETH_ENABLED is False"}

        ledger = self._contracts.get("VoteLedger")
        if not ledger:
            return {"submitted": False, "error": "VoteLedger contract not loaded"}

        try:
            from web3 import Web3

            # Extract parameters
            block_index = block["index"]
            block_hash = bytes.fromhex(block["block_hash"])
            prev_hash = bytes.fromhex(block["previous_hash"])
            merkle_root = bytes.fromhex(block["merkle_root"])
            sealer_sig_b64 = block.get("sealer_sig", "")

            import base64
            sealer_sig_bytes = base64.b64decode(sealer_sig_b64) if sealer_sig_b64 else b""

            candidate_ids = list(candidate_tally.keys())
            candidate_votes = [candidate_tally[cid] for cid in candidate_ids]
            voter_hashes = [
                bytes.fromhex(v["voter_hash"])
                for v in block.get("votes", [])
                if v.get("voter_hash")
            ]

            fn = ledger.functions.submitBlock(
                booth_id,
                block_index,
                block_hash,
                prev_hash,
                merkle_root,
                sealer_sig_bytes,
                candidate_ids,
                candidate_votes,
                voter_hashes,
            )

            tx_hash = self._send_tx(fn)
            if tx_hash:
                return {"submitted": True, "tx_hash": tx_hash}
            return {"submitted": False, "error": "Transaction failed"}

        except Exception as e:
            return {"submitted": False, "error": str(e)}

    def get_candidate_tally(self, candidate_id: str) -> int:
        """Get on-chain tally for a candidate."""
        if not self._enabled:
            return 0
        ledger = self._contracts.get("VoteLedger")
        if not ledger:
            return 0
        try:
            return ledger.functions.getCandidateTally(candidate_id).call()
        except Exception as e:
            logger.error(f"[Web3Bridge] Tally query failed: {e}")
            return 0

    def declare_results(self, winner_id: str) -> dict:
        """Declare results via ElectionOrchestrator."""
        if not self._enabled:
            return {"success": False, "reason": "ETH disabled"}
        orchestrator = self._contracts.get("ElectionOrchestrator")
        if not orchestrator:
            return {"success": False, "error": "Orchestrator not loaded"}
        try:
            fn = orchestrator.functions.declareResults(winner_id)
            tx_hash = self._send_tx(fn)
            return {"success": bool(tx_hash), "tx_hash": tx_hash}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_election_status(self) -> dict:
        """Get current on-chain election status from Orchestrator."""
        if not self._enabled:
            return {"enabled": False}
        orchestrator = self._contracts.get("ElectionOrchestrator")
        if not orchestrator:
            return {"enabled": True, "error": "Orchestrator not loaded"}
        try:
            result = orchestrator.functions.getElectionStatus().call()
            return {
                "enabled": True,
                "started": result[0],
                "closed": result[1],
                "result_state": result[2],
                "winner_id": result[3],
                "finalized": result[4],
                "open_disputes": result[5],
            }
        except Exception as e:
            return {"enabled": True, "error": str(e)}
