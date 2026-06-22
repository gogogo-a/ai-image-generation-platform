# NEXT_AGENT_HANDOFF

## 项目状态

项目路径：`/Users/haogeng/Desktop/接单/240-图片生成模型`

这是一个 FastAPI 后端 + Vue/Vite 前端项目：

- 后端源码：`system/backend/app`
- 前端源码：`system/frontend`
- 静态前端产物：`system/backend/public`
- 当前运行数据库：`system/backend/data/app.sqlite3`
- 当前密钥文件：`system/backend/data/secret.key`
- Linux 部署包：`图片生成模型-linux-deploy.zip`

用户要求：

- 页面不要出现 debug、调试说明、接口说明、开发痕迹类文案。
- 页面文案直接给用户看，不写“这里用了什么接口”“刚改了什么”等程序员说明。
- 上传 Linux 包时要带数据库；本次包内包含 `system/backend/data/app.sqlite3` 和 `system/backend/data/secret.key`。

## 当前已完成能力

### 账号、邀请和登录

- 登录字段改为“邮箱或手机号”，后端用邮箱或手机号匹配用户。
- 邀请可填邮箱或手机号，至少一个有效。
- 手机号只做基础格式和唯一性校验，不接短信验证码。
- 注册页根据邀请绑定的邮箱或手机号展示账号，不要求用户另填账号。
- 邀请码只能使用一次，使用后记录 `used_by` 和 `used_at`。
- 已使用邀请不能删除。
- 个人信息页支持修改密码。
- 用户管理页支持管理员重置用户密码。

### 管理员授权

- 新增“只授权使用”模式，不复制管理员 API Key 或模板给普通用户。
- 邀请创建时可分配可见导航、可用 API Key、图片模板、标题模板。
- 用户注册后继承邀请里的授权。
- 用户管理页只保留导航权限编辑。
- API 配置页和模板管理页提供“分配用户”按钮，点击后在模态框中分页加载用户。
- 普通用户只能使用自己的和管理员分配给自己的 API Key/模板。
- 普通用户不能看到完整 API Key，也不能编辑或删除管理员原始配置。
- 后端关键生成链路会校验 API Key、图片模板、标题模板使用权限。

### API 配置和模板管理

- API 配置列表分页显示。
- 图片模板和标题模板共用模板管理页，按类型切换，列表分页显示。
- API 配置新增、编辑都使用模态框，不平铺表单。
- 模板新增、编辑都使用模态框，不平铺表单。
- API 配置和模板管理都有“分配用户”模态框，并分页加载用户。
- 四个管理页都支持后端模糊搜索：
  - API 配置：名称、中转地址、图片模型、文本模型。
  - 模板管理：名称、说明、提示词。
  - 用户管理：邮箱、手机号、角色。
  - 邀请管理：邮箱、手机号、邀请码。
- 管理页搜索都走后端分页接口，搜索后回到第 1 页，翻页保留关键词。
- 搜索栏布局已经调整：管理页搜索输入和按钮同一行，输入占主要宽度，按钮占较小宽度；移动端自动单列。

### 导航权限

- 管理员默认拥有全部导航，不受分配限制。
- 普通用户默认导航：图片生成、批量改图、标题生成、作品记录、个人信息。
- `/api/auth/me` 返回当前用户可见导航。
- 侧边栏和路由守卫会按导航权限控制。
- 直接访问不可见页面会跳到可访问页面。

### 图片预览、下载和清理

- 列表和图片墙使用缩略图。
- 点击预览和下载优先使用高清原图。
- 原图缺失时，预览和下载自动降级使用缩略图。
- 原图和缩略图都不存在时返回“图片已清理”。
- 单图下载和任务批量下载都支持原图缺失时使用缩略图补齐。
- 后端启动时开启本地时间每天 00:00 的图片清理任务。
- 清理规则：
  - 超过生成 3 天删除 `storage/outputs` 原图。
  - 超过生成 7 天删除 `storage/thumbnails` 缩略图。
  - 只删除文件，不删除任务、生成记录和图片记录。
- 任务中心顶部提示：`3天内高清图片会自动清理，请及时保存必要图片。`

### 任务中心和历史记录

- 任务中心 `/history` 支持任务名称模糊搜索、任务类型筛选、管理员用户筛选。
- 筛选区已调整为同一行布局：
  - 任务名称占主要宽度。
  - 任务类型、用户、搜索按钮在同一行靠右。
  - 移动端自动单列。
- 任务中心显示当前用户或当前筛选用户实际生成图片总数。
- 历史列表和详情页图片加载使用缩略图。
- 任务详情弹窗预览使用高清预览地址，原图清理后显示缩略图。
- 用户可控制任务是否允许管理员查看。
- 管理员只能查看自己任务和用户允许管理员查看的任务。

### 数据报表

- 报表支持时间范围、用户、任务类型筛选。
- 报表统计真实 `generated_images` 图片数量，不只看任务预计数量。
- 报表展示：
  - 任务总数。
  - 已完成。
  - 未完成。
  - 实际生成图片。
  - 单图平均用时。
  - 统计样本数。
- 图片趋势按时间作为横轴，按图片数量作为纵轴。
- 用户图片排行按用户实际生成图片数量统计。
- 图表使用 ECharts，已重新调整多色配色、tooltip、坐标轴、网格线和卡片背景，避免默认单色廉价视觉。

### 标题生成

- 标题模板按用户隔离，普通用户可使用自己的和管理员分配的标题模板。
- 标题生成使用文本模型，只允许使用有权限的 API Key。
- 标题会话、消息按用户隔离。

## 当前数据库状态

本次打包使用数据库：`system/backend/data/app.sqlite3`

校验结果：

- `PRAGMA integrity_check` 返回 `ok`
- `users = 3`
- `api_channels = 3`
- `tasks = 38`
- `generated_images = 66`
- `style_templates = 5`
- `title_templates = 4`

当前用户：

- `admin@local`，角色 `admin`，启用，`can_view_all = 1`
- `genghao818@gmail.com`，普通用户，启用
- `title-user-check@example.com`，普通用户，启用

注意：

- 包内带 `system/backend/data/secret.key`，用于解密当前数据库里的 API Key。
- 包内不带 `system/backend/storage`，图片文件如果需要保留，要继续使用服务器原有 storage。

## 部署包规则

部署包名：`图片生成模型-linux-deploy.zip`

包含：

- `system/backend/app`
- `system/backend/requirements.txt`
- `system/backend/public`
- `system/backend/data/app.sqlite3`
- `system/backend/data/secret.key`
- `system/start_linux.sh`

排除：

- `system/backend/storage`
- `system/backend/.env`
- `system/backend/.venv`
- `system/backend/runtime`
- `system/backend/tests`
- `system/backend/.pytest_cache`
- `system/python-linux`
- `__pycache__`
- `.DS_Store`

启动说明：

- `system/start_linux.sh` 默认端口是 `9001`。
- 可用 `PORT=9000 bash system/start_linux.sh` 指定端口。
- 如果已有 PID 文件指向运行中的服务，会先停止旧服务。
- 如果端口被其他监听进程占用，会尝试释放该端口再启动。

## 验证命令

后端测试：

```bash
system/backend/.venv/bin/python -m pytest system/backend/tests -q
```

前端构建：

```bash
cd system/frontend
npm run build
```

同步前端产物：

```bash
rm -rf system/backend/public/*
cp -R system/frontend/dist/* system/backend/public/
```

数据库校验：

```bash
sqlite3 system/backend/data/app.sqlite3 "PRAGMA integrity_check;"
sqlite3 system/backend/data/app.sqlite3 "SELECT id,email,phone,role,is_active,can_view_all FROM users ORDER BY id;"
sqlite3 system/backend/data/app.sqlite3 "SELECT 'api_channels', COUNT(*) FROM api_channels UNION ALL SELECT 'tasks', COUNT(*) FROM tasks UNION ALL SELECT 'generated_images', COUNT(*) FROM generated_images;"
```

文案检查：

```bash
git diff -- system/frontend/src system/backend/app system/backend/tests | rg -n "debug|调试|console\\.log|TODO|接口说明|新修改|这里用了"
```

## 本次最终验证

- 后端完整测试：`60 passed`
- 前端构建：通过
- 最新前端产物已同步到 `system/backend/public`
- 文案检查未发现 debug、调试说明、接口说明、开发痕迹类内容

## 给下一个 Agent 的注意事项

- 不要随意覆盖 `system/backend/data/secret.key`，否则当前数据库内 API Key 可能无法解密。
- 不要把 `storage` 打入 Linux 包，除非用户明确要求带图片文件；当前包保留服务器原有图片目录。
- 如果用户继续要求 UI 调整，优先改现有组件和 CSS，不要加入解释性开发文案。
- 如果用户要求重新打包，先跑前端构建并同步到 `system/backend/public`，再打 zip。
