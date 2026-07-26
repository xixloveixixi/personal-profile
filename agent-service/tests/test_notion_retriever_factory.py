import os
import unittest
from unittest.mock import patch

from app.config import Settings
from app.services.elasticsearch_notion import ElasticsearchNotionRetriever
from app.services.notion_retrieval import FixtureNotionRetriever
from app.services.notion_retriever_factory import build_notion_retriever


class NotionRetrieverFactoryTests(unittest.TestCase):
    def setUp(self):
        self.fallback = FixtureNotionRetriever(())

    def test_disabled_by_default_keeps_fixture_fallback(self):
        settings = Settings(elasticsearch_enabled=False)
        result = build_notion_retriever(self.fallback, settings=settings)
        self.assertIs(result, self.fallback)

    def test_enabled_configuration_builds_es_retriever_without_network_call(self):
        settings = Settings(
            elasticsearch_enabled=True,
            elasticsearch_url="http://elasticsearch:9200",
            elasticsearch_index_alias="private_notion_chunks_current",
            elasticsearch_index_version="v1",
        )
        result = build_notion_retriever(self.fallback, settings=settings)
        self.assertIsInstance(result, ElasticsearchNotionRetriever)
        self.assertEqual(result._index_version, "v1")

    def test_enabled_v2_configuration_builds_parent_child_retriever(self):
        settings = Settings(
            elasticsearch_enabled=True,
            elasticsearch_url="http://elasticsearch:9200",
            elasticsearch_index_alias="private_notion_chunks_current",
            elasticsearch_index_version="v2",
        )
        result = build_notion_retriever(self.fallback, settings=settings)
        self.assertIsInstance(result, ElasticsearchNotionRetriever)
        self.assertEqual(result._index_version, "v2")

    def test_environment_overrides_private_database_id_without_committing_value(self):
        with patch.dict(os.environ, {"NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID": "database-from-env"}, clear=False):
            settings = Settings()
        self.assertEqual(settings.notion_interview_knowledge_database_id, "database-from-env")


if __name__ == "__main__":
    unittest.main()
