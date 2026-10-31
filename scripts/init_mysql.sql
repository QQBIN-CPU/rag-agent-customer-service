-- ============================================================
-- 智扫通智能客服 - MySQL 数据库初始化脚本
-- 使用方法：
--   方式1：命令行执行
--     mysql -u root -p < scripts/init_mysql.sql
--   方式2：登录 MySQL 后 source
--     mysql -u root -p
--     source scripts/init_mysql.sql
-- ============================================================

-- 1. 创建数据库
--    utf8mb4 支持所有中文字符和 emoji，必须用这个，不能用 utf8（utf8在MySQL中是utf8mb3，最多3字节，不支持emoji）
--    utf8mb4_unicode_ci 是排序规则，比 utf8mb4_general_ci 更准确（支持特殊字符排序）
CREATE DATABASE IF NOT EXISTS `zhisaotong`
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

-- 2. 创建专用数据库用户（推荐，不要直接用 root 连应用）
--    把下面的 'zhisaotong_user' 和 'your_strong_password' 改成你自己的
--    如果你想直接用 root，可以跳过这一步
CREATE USER IF NOT EXISTS 'zhisaotong_user'@'%' IDENTIFIED BY 'your_strong_password';

-- 3. 授权：给专用用户分配 zhisaotong 库的所有权限
--    WITH GRANT OPTION 表示该用户可以把权限再授予其他用户（一般不需要，可去掉）
GRANT ALL PRIVILEGES ON `zhisaotong`.* TO 'zhisaotong_user'@'%';

-- 4. 刷新权限（使授权立即生效）
FLUSH PRIVILEGES;

-- 5. 验证：查看数据库是否创建成功
SHOW DATABASES LIKE 'zhisaotong';

-- 6. 验证：查看字符集和排序规则
SELECT
    SCHEMA_NAME AS '数据库名',
    DEFAULT_CHARACTER_SET_NAME AS '字符集',
    DEFAULT_COLLATION_NAME AS '排序规则'
FROM INFORMATION_SCHEMA.SCHEMATA
WHERE SCHEMA_NAME = 'zhisaotong';

-- ============================================================
-- 执行完上面的脚本后，修改 .env 中的 DATABASE_URL：
--
-- 方式A：用 root（简单，开发环境用）
--   DATABASE_URL=mysql+aiomysql://root:你的root密码@127.0.0.1:3306/zhisaotong?charset=utf8mb4
--
-- 方式B：用专用用户（推荐，生产环境用）
--   DATABASE_URL=mysql+aiomysql://zhisaotong_user:your_strong_password@127.0.0.1:3306/zhisaotong?charset=utf8mb4
--
-- 注意：密码中如果有特殊字符（@、:、/、?等），需要 URL 编码
--       比如密码是 "p@ss:word" → 编码为 "p%40ss%3Aword"
-- ============================================================
