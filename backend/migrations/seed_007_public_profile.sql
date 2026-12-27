SET NAMES utf8mb4;
-- public_profile 测试环境种子数据
-- 数据来源：公开页面现有 fallback 文案；仅用于本地 / 测试环境初始化。
-- 幂等：按 owner_id 唯一索引 upsert。

INSERT INTO public_profile (
  owner_id, display_name, headline, bio, avatar_url, current_focus,
  location, visibility, created_at, updated_at
) VALUES (
  1,
  '蒋乙菥',
  'AI应用研发工程师',
  '有技术追求的AI应用研发工程师，专注聚焦智能应用构建、性能优化与工程效率提升，持续探索前沿领域，坚持输出原创技术文章。',
  'https://personal-profile-8gv4.vercel.app/icons/myIcon.jpeg',
  'ISFJ ｜ 逛公园爱好者 ｜ 喜欢旅游 ｜ 爱追综艺 ｜ 享受生活',
  '',
  'public',
  NOW(3),
  NOW(3)
)
ON DUPLICATE KEY UPDATE
  display_name = VALUES(display_name),
  headline = VALUES(headline),
  bio = VALUES(bio),
  avatar_url = VALUES(avatar_url),
  current_focus = VALUES(current_focus),
  location = VALUES(location),
  visibility = VALUES(visibility),
  updated_at = NOW(3);
