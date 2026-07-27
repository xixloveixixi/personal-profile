-- Stage 13 historical source extension for knowledge_suggestion.
-- Runs after the base knowledge_suggestion table migration and is safe on reruns.

SET @stage13_add_review_column = (
  SELECT IF(
    COUNT(*) = 0,
    'ALTER TABLE knowledge_suggestion ADD COLUMN source_interview_review_id BIGINT UNSIGNED NULL COMMENT ''source interview_review id'' AFTER source_message_id',
    'SELECT 1'
  )
  FROM information_schema.columns
  WHERE table_schema = DATABASE()
    AND table_name = 'knowledge_suggestion'
    AND column_name = 'source_interview_review_id'
);
PREPARE stage13_stmt FROM @stage13_add_review_column;
EXECUTE stage13_stmt;
DEALLOCATE PREPARE stage13_stmt;

SET @stage13_add_review_index = (
  SELECT IF(
    COUNT(*) = 0,
    'ALTER TABLE knowledge_suggestion ADD KEY idx_owner_review_status (owner_id, source_interview_review_id, status)',
    'SELECT 1'
  )
  FROM information_schema.statistics
  WHERE table_schema = DATABASE()
    AND table_name = 'knowledge_suggestion'
    AND index_name = 'idx_owner_review_status'
);
PREPARE stage13_stmt FROM @stage13_add_review_index;
EXECUTE stage13_stmt;
DEALLOCATE PREPARE stage13_stmt;
