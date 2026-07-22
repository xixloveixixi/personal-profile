-- Stage 13: 问题分类与用户校正来源。
-- 历史问题默认按普通八股处理，避免未经用户确认使用个人证据。
ALTER TABLE interview_review_question
  ADD COLUMN question_type VARCHAR(32) NOT NULL DEFAULT 'general_technical' AFTER answer,
  ADD COLUMN question_type_source VARCHAR(16) NOT NULL DEFAULT 'model' AFTER question_type;
