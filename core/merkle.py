"""
core/merkle.py — Merkle tree with per-vote proofs inside blocks.

Uses SHA-256 for all hashing. Duplicates last node if odd count at any level.
"""

from typing import List, Optional, Dict
from core.crypto import sha256

ZERO_ROOT = "0" * 64


class MerkleTree:
    """Merkle tree for per-vote proofs inside blocks."""

    def __init__(self, items: List[str]):
        """
        Build Merkle tree from list of vote JSON strings.

        Leaves = sha256 of each item.
        Duplicates last node if odd count at any level.
        """
        self._items = items

        if not items:
            self._layers: List[List[str]] = [[]]
            self._root = ZERO_ROOT
            return

        # Build leaves
        leaves = [sha256(item) for item in items]
        self._layers = [leaves]

        # Build tree bottom-up
        current_layer = leaves
        while len(current_layer) > 1:
            next_layer = []
            # If odd, duplicate last element
            if len(current_layer) % 2 == 1:
                current_layer = current_layer + [current_layer[-1]]
            for i in range(0, len(current_layer), 2):
                combined = current_layer[i] + current_layer[i + 1]
                next_layer.append(sha256(combined))
            self._layers.append(next_layer)
            current_layer = next_layer

        self._root = self._layers[-1][0] if self._layers[-1] else ZERO_ROOT

    @property
    def root(self) -> str:
        """Return the Merkle root hash."""
        return self._root

    def get_proof(self, index: int) -> Optional[List[Dict]]:
        """
        Get Merkle proof for the item at the given index.

        Returns list of {"hash": str, "position": "left"|"right"}.
        Returns None if index out of range.
        """
        if not self._items or index < 0 or index >= len(self._items):
            return None

        proof = []
        current_index = index

        for layer_idx in range(len(self._layers) - 1):
            layer = list(self._layers[layer_idx])
            # Pad if odd
            if len(layer) % 2 == 1:
                layer = layer + [layer[-1]]

            if current_index % 2 == 0:
                # Current is left, sibling is right
                sibling_index = current_index + 1
                proof.append({
                    "hash": layer[sibling_index],
                    "position": "right",
                })
            else:
                # Current is right, sibling is left
                sibling_index = current_index - 1
                proof.append({
                    "hash": layer[sibling_index],
                    "position": "left",
                })

            current_index //= 2

        return proof

    @staticmethod
    def verify_proof(item: str, proof: List[Dict], root: str) -> bool:
        """
        Verify a Merkle proof.

        item: original vote JSON string (not hash)
        proof: from get_proof()
        root: merkle_root from block
        Returns True only if proof is valid and leads to root.
        """
        try:
            current_hash = sha256(item)

            for step in proof:
                sibling_hash = step["hash"]
                position = step["position"]

                if position == "right":
                    combined = current_hash + sibling_hash
                elif position == "left":
                    combined = sibling_hash + current_hash
                else:
                    return False

                current_hash = sha256(combined)

            return current_hash == root
        except Exception:
            return False


def compute_merkle_root(items: List[str]) -> str:
    """Convenience function to compute Merkle root from a list of items."""
    tree = MerkleTree(items)
    return tree.root
