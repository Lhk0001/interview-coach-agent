-- docker compose 首次创建数据卷时由 MySQL 容器自动执行（仅首次生效）
-- 业务库 interview_coach 由 MYSQL_DATABASE 环境变量创建，这里补充测试库与授权

CREATE DATABASE IF NOT EXISTS `interview_coach`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE DATABASE IF NOT EXISTS `interview_coach_test`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

GRANT ALL PRIVILEGES ON `interview_coach`.* TO 'interview'@'%';
GRANT ALL PRIVILEGES ON `interview_coach_test`.* TO 'interview'@'%';
FLUSH PRIVILEGES;
