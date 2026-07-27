SET NAMES utf8mb4;

SET @drop_progress_percent = (
  SELECT IF(
    COUNT(*) > 0,
    'ALTER TABLE learning_goal DROP COLUMN progress_percent',
    'SELECT 1'
  )
  FROM information_schema.columns
  WHERE table_schema = DATABASE()
    AND table_name = 'learning_goal'
    AND column_name = 'progress_percent'
);
PREPARE drop_progress_stmt FROM @drop_progress_percent;
EXECUTE drop_progress_stmt;
DEALLOCATE PREPARE drop_progress_stmt;
