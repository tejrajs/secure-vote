"""
test/test_merkle.py — Unit tests for core/merkle.py
"""

import pytest
from core.merkle import MerkleTree, compute_merkle_root, ZERO_ROOT
from core.crypto import sha256


class TestMerkleTreeBasics:
    def test_empty_list_returns_zero_root(self):
        tree = MerkleTree([])
        assert tree.root == ZERO_ROOT
        assert tree.root == "0" * 64

    def test_single_item_returns_sha256(self):
        item = '{"vote": "A"}'
        tree = MerkleTree([item])
        assert tree.root == sha256(item)

    def test_two_items_root(self):
        items = ['{"vote": "A"}', '{"vote": "B"}']
        tree = MerkleTree(items)
        leaf_a = sha256(items[0])
        leaf_b = sha256(items[1])
        expected_root = sha256(leaf_a + leaf_b)
        assert tree.root == expected_root

    def test_four_items(self):
        items = [f'{{"vote": "{i}"}}' for i in range(4)]
        tree = MerkleTree(items)
        assert len(tree.root) == 64
        assert tree.root != ZERO_ROOT

    def test_root_is_deterministic(self):
        items = ['{"a": 1}', '{"b": 2}', '{"c": 3}']
        tree1 = MerkleTree(items)
        tree2 = MerkleTree(items)
        assert tree1.root == tree2.root

    def test_different_items_different_root(self):
        items1 = ['{"vote": "A"}', '{"vote": "B"}']
        items2 = ['{"vote": "C"}', '{"vote": "D"}']
        assert MerkleTree(items1).root != MerkleTree(items2).root


class TestOddLengthHandling:
    def test_three_items_odd(self):
        items = ['{"vote": "A"}', '{"vote": "B"}', '{"vote": "C"}']
        tree = MerkleTree(items)
        # Should not raise and should produce a valid 64-char root
        assert len(tree.root) == 64
        assert tree.root != ZERO_ROOT

    def test_five_items_odd(self):
        items = [f'{{"vote": "{i}"}}' for i in range(5)]
        tree = MerkleTree(items)
        assert len(tree.root) == 64
        assert tree.root != ZERO_ROOT

    def test_odd_proof_verifiable(self):
        items = ['{"vote": "A"}', '{"vote": "B"}', '{"vote": "C"}']
        tree = MerkleTree(items)
        for i in range(3):
            proof = tree.get_proof(i)
            assert proof is not None
            assert MerkleTree.verify_proof(items[i], proof, tree.root) is True


class TestMerkleProof:
    def setup_method(self):
        self.items = [
            '{"voter_hash": "aaa", "candidate_id": "C001"}',
            '{"voter_hash": "bbb", "candidate_id": "C002"}',
            '{"voter_hash": "ccc", "candidate_id": "C001"}',
            '{"voter_hash": "ddd", "candidate_id": "C003"}',
        ]
        self.tree = MerkleTree(self.items)

    def test_get_proof_returns_list(self):
        proof = self.tree.get_proof(0)
        assert isinstance(proof, list)
        assert len(proof) > 0

    def test_proof_for_each_leaf(self):
        for i in range(len(self.items)):
            proof = self.tree.get_proof(i)
            assert proof is not None
            assert MerkleTree.verify_proof(self.items[i], proof, self.tree.root) is True

    def test_proof_out_of_range_returns_none(self):
        assert self.tree.get_proof(-1) is None
        assert self.tree.get_proof(len(self.items)) is None
        assert self.tree.get_proof(100) is None

    def test_proof_empty_tree_returns_none(self):
        tree = MerkleTree([])
        assert tree.get_proof(0) is None

    def test_verify_proof_wrong_item(self):
        proof = self.tree.get_proof(0)
        wrong_item = '{"voter_hash": "zzz", "candidate_id": "C999"}'
        assert MerkleTree.verify_proof(wrong_item, proof, self.tree.root) is False

    def test_verify_proof_wrong_root(self):
        proof = self.tree.get_proof(0)
        wrong_root = "a" * 64
        assert MerkleTree.verify_proof(self.items[0], proof, wrong_root) is False

    def test_verify_proof_tampered_proof(self):
        proof = self.tree.get_proof(0)
        if proof:
            # Tamper a hash in the proof
            tampered_proof = list(proof)
            tampered_proof[0] = {"hash": "z" * 64, "position": proof[0]["position"]}
            assert MerkleTree.verify_proof(self.items[0], tampered_proof, self.tree.root) is False

    def test_proof_position_values(self):
        proof = self.tree.get_proof(0)
        assert proof is not None
        for step in proof:
            assert step["position"] in ("left", "right")
            assert len(step["hash"]) == 64


class TestComputeMerkleRoot:
    def test_convenience_function(self):
        items = ['{"a": 1}', '{"b": 2}']
        root = compute_merkle_root(items)
        assert root == MerkleTree(items).root

    def test_empty_list(self):
        assert compute_merkle_root([]) == ZERO_ROOT

    def test_single_item(self):
        item = '{"test": true}'
        assert compute_merkle_root([item]) == sha256(item)
