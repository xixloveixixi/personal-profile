import math
import unittest

from app.services.embedding import (
    EMBEDDING_DIMS,
    LocalDeterministicEmbeddingProvider,
    build_embedding_provider,
)


class LocalDeterministicEmbeddingProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = LocalDeterministicEmbeddingProvider()

    def test_vectors_are_fixed_dimension_finite_and_normalized(self):
        vectors = self.provider.embed(["消息平台失败补偿", "retry boundary"])

        self.assertEqual(len(vectors), 2)
        for vector in vectors:
            self.assertEqual(len(vector), EMBEDDING_DIMS)
            self.assertTrue(all(math.isfinite(value) for value in vector))
            self.assertGreater(math.sqrt(sum(value * value for value in vector)), 0.99)

    def test_same_text_is_stable_across_provider_instances_and_empty_text_is_nonzero(self):
        first = self.provider.embed(["消息平台失败补偿", "   "])
        second = LocalDeterministicEmbeddingProvider().embed(["消息平台失败补偿", "   "])

        self.assertEqual(first, second)
        self.assertGreater(sum(abs(value) for value in first[1]), 0.0)

    def test_validates_batch_and_text_types(self):
        self.assertEqual(self.provider.embed(()), ())
        with self.assertRaises(ValueError):
            self.provider.embed("not-a-batch")
        with self.assertRaises(ValueError):
            self.provider.embed(["ok", 1])

    def test_factory_only_exposes_local_bootstrap_provider(self):
        self.assertIsInstance(build_embedding_provider("local"), LocalDeterministicEmbeddingProvider)
        with self.assertRaisesRegex(ValueError, "unsupported_embedding_provider"):
            build_embedding_provider("alibaba")


if __name__ == "__main__":
    unittest.main()
