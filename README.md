# AI 图片生成管理后台

AI 图片生成管理后台是一套面向商品图生成、批量改图、标题生成和团队权限管理的应用。系统支持管理员配置模型密钥、管理图片模板和标题模板、生成邀请链接、分配用户可见导航与可用资源；普通用户可以按授权范围完成图片生成、批量改图、标题生成、历史查看和个人信息维护。

![登录页](docs/screenshots/01-login.png)

## 技术栈

| 模块 | 技术 |
| --- | --- |
| 前端 | Vue 3、Vite、Vue Router、ECharts、Lucide Icons |
| 后端 | FastAPI、Pydantic、Uvicorn |
| 数据库 | SQLite |
| 图片处理 | Pillow |
| 鉴权 | Token Session、密码哈希 |
| 模型服务 | OpenAI 兼容图片模型与文本模型接口 |
| 部署 | macOS / Linux Shell 启动脚本 |

## 系统架构图

```mermaid
flowchart TD
    U[用户] --> FE[Vue3 前端]
    FE --> API[FastAPI 后端]
    API --> DB[(SQLite 数据库)]
    API --> Storage[本地图片存储]
    API --> Thumb[缩略图缓存]
    API --> ImageModel[图片模型服务]
    API --> TextModel[文本模型服务]
    Admin[管理员] --> FE
    API --> Retention[图片清理任务]
```

## 功能图

```mermaid
mindmap
  root((AI 图片生成管理后台))
    图片生成
      单图生成
      多图输入
      模板提示词
      高清预览
    批量改图
      批量优化
      批量翻译
      并发处理
      任务重试
    标题生成
      多轮对话
      标题模板
      文本模型选择
    任务中心
      生成记录
      缩略图列表
      原图下载
      对比图下载
    管理功能
      API 配置
      模板管理
      用户管理
      邀请管理
      数据报表
```

## 数据流图

```mermaid
sequenceDiagram
    participant User as 用户
    participant Web as 前端页面
    participant API as FastAPI
    participant DB as SQLite
    participant Model as 模型服务
    participant Store as 图片存储

    User->>Web: 上传图片并选择模型/模板
    Web->>API: 创建生成任务
    API->>DB: 保存任务与输入图片信息
    API->>Model: 调用图片模型或文本模型
    Model-->>API: 返回生成结果
    API->>Store: 保存原图并生成缩略图
    API->>DB: 更新任务状态和图片记录
    Web->>API: 查询任务中心
    API-->>Web: 返回任务、缩略图、预览和下载地址
```

## 核心功能

- 图片生成：支持上传产品图、选择图片模型、选择风格模板、设置比例和清晰度。
- 批量改图：支持批量图片优化、批量图片翻译、并发处理、停止和重试。
- 标题生成：支持文本模型、标题模板、多轮对话和历史会话管理。
- 任务中心：展示任务进度、生成耗时、缩略图预览、高清预览、原图下载和对比图下载。
- 模板管理：支持图片模板和标题模板的新增、编辑、启停、搜索、分页和用户分配。
- API 配置：支持配置图片模型、文本模型、模型列表拉取、密钥脱敏和用户分配。
- 用户管理：支持邮箱或手机号账号、角色状态、手机号维护、密码修改和导航权限分配。
- 邀请管理：支持邮箱或手机号邀请、可见导航配置、一次性注册链接和分页搜索。
- 数据报表：按时间展示生成图片数量，支持管理员查看整体数据。
- 图片清理：高清原图按保留周期清理，缩略图保留更久，历史任务仍可查看。

## 页面展示

### 1 登录页

![登录页](docs/screenshots/01-login.png)

支持邮箱或手机号登录。

演示账号：

- 管理员：admin@local / 123456

---

### 2 图片生成

![图片生成](docs/screenshots/02-generate.png)

支持：

- 上传产品图片
- 选择 API 配置和图片模型
- 选择风格模板
- 设置生成数量、比例、尺寸和质量

---

### 3 批量改图

![批量改图](docs/screenshots/03-batch-image.png)

支持：

- 批量上传图片
- 批量优化和批量翻译
- 模板提示词
- 任务并发处理

---

### 4 标题生成

![标题生成](docs/screenshots/04-titles.png)

支持：

- 文本模型选择
- 标题模板选择
- 多轮标题生成
- 会话记录管理

---

### 5 任务中心

![任务中心](docs/screenshots/05-history.png)

支持：

- 任务列表和任务搜索
- 任务状态、进度和耗时展示
- 缩略图预览
- 高清图预览和下载
- 对比图下载

演示数据：

- 任务：38
- 生成图片：66

---

### 6 数据报表

![数据报表](docs/screenshots/06-dashboard.png)

支持：

- 总生成量统计
- 按日期查看生成趋势
- 按用户筛选数据
- 管理员查看整体生成情况

---

### 7 模板管理

![模板管理](docs/screenshots/07-templates.png)

支持：

- 图片模板管理
- 标题模板管理
- 模糊搜索
- 分页查看
- 分配用户

演示数据：

- 图片模板：5
- 标题模板：4

---

### 8 API 配置

![API 配置](docs/screenshots/08-settings.png)

支持：

- 新增和编辑 API 配置
- 图片模型和文本模型区分
- 模型列表拉取
- 密钥脱敏展示
- 分配用户使用

演示数据：

- API 配置：3

---

### 9 用户管理

![用户管理](docs/screenshots/09-users.png)

支持：

- 用户搜索和分页
- 修改手机号
- 修改密码
- 修改角色、状态和导航权限

演示数据：

- 用户：3

## 快速启动

### macOS 启动

```bash
cd system
chmod +x start_macos.sh
./start_macos.sh
```

默认从 `9000` 开始检测可用端口，启动成功后终端会显示访问地址。

### Linux 启动

```bash
cd system
chmod +x start_linux.sh
./start_linux.sh
```

Linux 默认端口为 `9451`。如果服务器防火墙未开放该端口，需要先放行端口后再访问。

### 常用命令

```bash
./start_linux.sh start
./start_linux.sh stop
./start_linux.sh restart
./start_linux.sh status
./start_linux.sh logs
```

## 目录结构

```text
system/
  backend/        后端服务、数据库、图片存储和静态页面
  frontend/       前端源码
  start_macos.sh  macOS 启动脚本
  start_linux.sh  Linux 启动脚本
docs/
  screenshots/    README 页面截图
```

## 部署说明

- `system/backend/data/app.sqlite3` 是业务数据库。
- `system/backend/data/secret.key` 用于解密已保存的 API Key。
- `system/backend/storage` 保存上传图片、生成图片和缩略图。
- 如果迁移已有数据，需要同时保留数据库、密钥和图片存储目录。
- 如果只部署代码，不需要携带数据库文件。
