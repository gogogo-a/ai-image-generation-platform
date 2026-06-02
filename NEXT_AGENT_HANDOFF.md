# NEXT_AGENT_HANDOFF

## 项目状态

项目路径：`/Users/haogeng/Desktop/接单/240-图片生成模型`

这是一个 FastAPI 后端 + Vue/Vite 前端项目：

- 后端源码：`system/backend/app`
- 前端源码：`system/frontend`
- 静态前端产物：`system/backend/public`
- 后端虚拟环境：`system/backend/.venv`
- 服务器数据库底稿：根目录 `app.sqlite3`
- 发布用迁移数据库：`release_db/app.sqlite3`
- Linux 部署包：`图片生成模型-linux-deploy.zip`

用户要求：

- 不要有 debug 语句。
- 用户可见文案不要写接口、技术实现、修改说明等面向程序员的内容。
- 登录页不要预填或展示管理员账号密码。
- 上传服务器的数据库要以根目录 `app.sqlite3` 为底稿，保留服务器历史数据，并补齐最新结构。
- 服务器库里的密钥和历史任务记录都归属 `admin@local`。

## 当前主要逻辑

### 账号、邀请和密码

- 用户身份已经改为邮箱，不再使用独立账号名。
- 默认管理员为 `admin@local / 123456`。
- 登录页输入框为空，只输入邮箱和密码。
- 邀请码绑定邮箱，注册页通过邀请码读取邮箱，用户只填写密码和确认密码。
- 邀请码只能使用一次，使用后记录 `used_by` 和 `used_at`。
- 已使用邀请不能删除。
- 个人信息页 `/profile` 支持修改密码。
- 管理端用户管理支持重置用户密码。

### API 配置

- API 配置按用户隔离。
- 每个用户只看到和使用自己的 API 配置。
- 旧数据库中没有 `user_id` 的 API 配置会迁移到 `admin@local`。
- 生图、批量改图、标题生成分别使用独立的前端缓存键，互不覆盖。
- 历史任务重试使用原任务的 `channel_id`，不会自动切换到当前默认 API。

### 模板

- 图片风格模板按用户隔离。
- 旧数据库中没有 `user_id` 的图片模板会迁移到 `admin@local`。
- 新用户图片模板初始为空。
- 图片生成只能使用当前用户自己的图片模板。
- 标题模板保留系统标题模板 + 用户自有模板逻辑。

### 历史列表和图片加载

- 历史列表使用 `thumbnail_url || preview_url`。
- 图片标签使用 `loading="lazy"` 和 `decoding="async"`。
- 后端新增缩略图目录，缩略图不存在时按需生成并缓存。
- 新生成图片保存时同步生成缩略图。
- 新增 `GET /api/images/{image_id}/thumbnail`。
- `/api/tasks` 首次加载返回完整分页数据和 `cursor`。
- 新增 `/api/tasks/changes`，轮询时只返回变更任务和新增图片。
- 当前页没有运行中任务时不继续高频轮询。

### 权限和可见性

- 普通用户只能看自己的任务、图片、模板、API 配置、标题会话。
- 管理员可以通过用户筛选查看任务。
- 任务支持 `admin_visible`，用户可决定管理员是否能查看。
- 详情页和缩略图接口沿用任务可见性校验。

### 报表和标题生成

- 报表支持任务类型筛选。
- 报表增加平均单图用时、样本数、按用户和日期的平均用时。
- 标题生成会话、消息、标题模板按用户隔离。
- 标题生成使用当前用户自己的文本模型配置。

## 数据库迁移和发布库

根目录 `app.sqlite3` 是服务器数据库底稿，不能删除，也不要提交到 git。

发布库生成方式：

1. 复制根目录 `app.sqlite3` 到 `release_db/app.sqlite3`。
2. 使用当前后端 `init_db()` 对副本补齐表和字段。
3. 不导入本地 `system/backend/data/app.sqlite3`。
4. 不复制本地 `.env` 或 `secret.key`。
5. 部署包中包含 `system/backend/data/app.sqlite3`，该文件来自 `release_db/app.sqlite3`。

当前发布库核对结果：

- `admin@local` 存在，角色为 `admin`，`is_active = 1`，`can_view_all = 1`。
- `123456` 使用当前后端密码校验通过。
- `users = 1`
- `api_channels = 2`
- `tasks = 8`
- `generations = 8`
- `generated_images = 160`
- `style_templates = 4`
- `title_templates = 4`
- 两条 `api_channels.user_id` 都是 `admin@local`。
- 所有 `tasks.user_id` 都是 `admin@local`。
- 所有 `generations.user_id` 都是 `admin@local`。
- `PRAGMA integrity_check` 返回 `ok`。

## 部署包规则

部署包名：`图片生成模型-linux-deploy.zip`

包含：

- `system/backend`
- `system/backend/public`
- `system/backend/data/app.sqlite3`
- `system/start_linux.sh`

排除：

- `system/backend/storage`
- `system/backend/.env`
- `system/backend/.venv`
- `system/backend/runtime`
- `system/backend/data/secret.key`
- `system/python-linux`
- 测试缓存、`__pycache__`、`.DS_Store`

注意：

- 部署包会带新的 `app.sqlite3`，用于服务器替换数据库。
- 部署包不带 `storage`，服务器图片文件仍依赖服务器原有 `backend/storage`。
- 如果服务器当前 `secret.key` 与这份服务器库匹配，原有 API Key 可继续解密。
- `system/start_linux.sh` 默认端口是 9001。直接执行或执行 `start` 时，如果已有 PID 文件指向运行中的服务，会先停止旧服务；如果 `PORT` 指定端口被其他监听进程占用，会先释放该端口再启动，不再自动切换到其他端口。

## 验证命令

后端编译：

```bash
system/backend/.venv/bin/python -m compileall system/backend/app
```

后端测试：

```bash
system/backend/.venv/bin/python -m pytest system/backend/tests
```

前端构建：

```bash
cd system/frontend
npm run build
```

包内数据库检查示例：

```bash
sqlite3 release_db/app.sqlite3 "PRAGMA integrity_check;"
sqlite3 release_db/app.sqlite3 "SELECT id,email,role,is_active,can_view_all FROM users WHERE email='admin@local';"
sqlite3 release_db/app.sqlite3 "SELECT 'api_channels_non_admin', COUNT(*) FROM api_channels WHERE user_id != (SELECT id FROM users WHERE email='admin@local') OR user_id IS NULL;"
```

前端登录敏感文案检查：

```bash
rg -n 'admin@local|123456|管理员账号|管理员密码|auth-hint|username:\s*["'\'']admin|password:\s*["'\'']123456' system/frontend/src system/frontend/dist system/backend/public || true
```

## 临时文件

这些文件和目录只用于服务器数据迁移和打包，已加入 `.gitignore`：

- `app.sqlite3`
- `release_db/`
- `zip_check/`
- `linux_release/`
- `图片生成模型-linux-deploy.zip`

不要把服务器数据库、发布库、解包校验目录提交到 git。
