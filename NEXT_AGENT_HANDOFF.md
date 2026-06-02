# NEXT_AGENT_HANDOFF

## 当前状态

项目路径：`/Users/haogeng/Desktop/接单/240-图片生成模型`

这是一个 FastAPI 后端 + Vue/Vite 前端项目：

- 后端源码：`system/backend/app`
- 前端源码：`/Users/haogeng/Desktop/接单/240-图片生成模型/system/frontend`
- 本地开发使用 `system/frontend` 的热重启服务，不到部署阶段不要构建打包
- 前端构建命令只在部署或明确需要检查生产包时使用：在 `system/frontend` 下执行 `npm run build`
- 后端基础语法检查：在项目根目录执行 `python -m compileall system/backend/app`

当前工作区存在未提交改动。下一个 agent 不要随意回退这些改动，尤其不要回退不属于当前任务的文件。

当前 `git status --short` 里包含：

- 已修改：`system/backend/app/controllers/admin_controller.py`
- 已修改：`system/backend/app/services/serializers.py`
- 已修改：`system/backend/app/task_runner.py`
- 已修改：`system/frontend/src/views/GenerateView.vue`
- 已修改：`system/frontend/src/views/BatchImageView.vue`
- 已修改：`system/frontend/src/views/TitleWorkbenchView.vue`
- 已修改：`system/frontend/src/views/DashboardView.vue`
- 已修改：`system/frontend/src/styles.css`
- 已修改：`system/frontend/src/utils/taskRuntime.js`
- 已修改/删除/新增：`system/backend/public/index.html` 和 `system/backend/public/assets/*` 构建产物

## 当前目标

用户最近的需求是：

1. 作品记录重试时使用任务上次使用的 API 和模型。
2. 生图、批量生图、标题生成分别记住自己的 API 选择，下次进入对应功能不需要重新选择。
3. 生图和批量生图要兼容旧浏览器缓存 `selected_api_channel`、`selected_image_model_{channelId}`。
4. 不新增 debug 语句，不在用户界面增加“用了什么接口/改了什么”的技术说明文案。

## 已完成内容

### API 选择独立缓存

已在 `system/frontend/src/views/GenerateView.vue` 完成：

- 新缓存键：`selected_generate_api_channel`
- 新模型缓存键：`selected_generate_image_model_{channelId}`
- 兼容旧缓存：`selected_api_channel`、`selected_image_model_{channelId}`
- 初始选择顺序：生图缓存 -> 旧缓存 -> 当前默认 API -> API 列表第一个
- 用户切换 API 或模型后写入生图自己的缓存
- 创建任务时再次确认写入缓存

已在 `system/frontend/src/views/BatchImageView.vue` 完成：

- 新缓存键：`selected_batch_image_api_channel`
- 新模型缓存键：`selected_batch_image_model_{channelId}`
- 兼容旧缓存：`selected_api_channel`、`selected_image_model_{channelId}`
- 初始选择顺序：批量生图缓存 -> 旧缓存 -> 当前默认 API -> API 列表第一个
- 用户切换 API 或模型后写入批量生图自己的缓存
- 创建任务时再次确认写入缓存

已在 `system/frontend/src/views/TitleWorkbenchView.vue` 完成：

- 保留原缓存键：`selected_title_api_channel`
- 保留原模型缓存键：`selected_title_text_model`
- 补齐初始选择顺序：当前已选值 -> 标题缓存 -> 当前默认 API -> API 列表第一个
- 发送标题消息前再次确认写入标题缓存
- `loadBase()` 刷新后优先保留当前页面已选 API

### 重试使用原任务 API

后端运行器 `system/backend/app/task_runner.py` 当前逻辑是：

- `run_task()` 使用 `tasks.channel_id` 查询 `api_channels`
- 如果原 API 配置不存在，任务失败并提示 `API 配置不可用，请重新选择配置。`
- `_process_generation()` 使用每条 `generations.model` 覆盖通道默认模型
- 没有自动切换到当前默认 API

这满足“重试使用上次 API 和模型，不自动换 API”的需求。

### 任务响应补充 channel_id

已在 `system/backend/app/services/serializers.py` 的 `task_response()` 中返回：

- `channel_id`

这方便后续前端或排查确认任务原始 API。

## 工作区里其它已存在改动

这些改动不全是本次 API 缓存需求的一部分。下一个 agent 需要先确认它们是否要保留。

### 数据报表相关

`system/backend/app/controllers/admin_controller.py` 当前增加了：

- 报表 `task_type` 参数校验，只允许空值、`image`、`batch_image`
- 空任务类型时只统计 `image` 和 `batch_image`
- 单图平均用时统计：`avg_image_seconds`
- 用时样本数：`duration_item_count`
- 按账号统计平均用时：`duration_by_user`

`system/frontend/src/views/DashboardView.vue` 当前增加了：

- 任务类型筛选
- 单图平均用时和统计样本数指标
- 账号平均用时表

`system/frontend/src/styles.css` 当前增加了：

- 报表筛选布局调整
- 平均用时表样式
- runtime 面板样式

### 任务运行展示相关

`system/frontend/src/utils/taskRuntime.js` 当前移除了运行项文案里的 `处理位 {active_slot}`。

`system/backend/app/task_runner.py` 当前还包含：

- 批量任务跳过已完成 generation
- 没有剩余 generation 时直接完成任务
- 启动任务时按剩余图片数重置 runtime 并发状态

这些看起来和运行状态展示、重试剩余图片相关，但下个 agent 应该再次核对是否属于用户期望范围。

### 构建产物

`system/backend/public/index.html` 和 `system/backend/public/assets/*` 当前是脏的：

- 有多个旧 asset 被删除
- 有新的 asset 文件未跟踪
- 这可能来自之前的构建或发布打包

下个 agent 如果要提交代码，需要决定是否一并提交这些构建产物。不要在未确认前清理或回退。

## 未完成内容

1. 尚未做浏览器端人工验证。
2. 尚未创建自动化测试覆盖 localStorage 缓存选择顺序。
3. 尚未通过真实 API 创建任务验证重试链路。
4. 尚未确认构建产物是否需要纳入提交。
5. 尚未提交 git commit。

## 注意事项

- 用户明确要求不要有任何 debug 语句。
- 用户明确要求不要在用户可见文案里写“这里用了某接口”“这里新修改了什么”之类面向程序员的说明。
- 不要回退已有脏文件，除非用户明确要求。
- 生图、批量生图、标题生成的缓存必须互不覆盖。
- 生图和批量生图仍要兼容旧缓存，避免老用户第一次打开页面时丢失已选 API。
- 作品记录重试不能 fallback 到当前默认 API，否则会违背“用上次使用的 API”。
- 具体前端代码和本地开发目录是 `/Users/haogeng/Desktop/接单/240-图片生成模型/system/frontend`。
- 本地开发用 `system/frontend` 的热重启服务验证；不到部署阶段不要运行构建打包，避免改动 `system/backend/public` 构建产物。

## 验证步骤

已经执行并通过：

```bash
cd /Users/haogeng/Desktop/接单/240-图片生成模型/system/frontend
npm run build
```

结果：

- 构建成功
- Vite 只提示 chunk 体积超过 500 kB，不是失败

已经执行并通过：

```bash
cd /Users/haogeng/Desktop/接单/240-图片生成模型
python -m compileall system/backend/app
```

结果：

- 后端 Python 文件编译通过

建议下一个 agent 继续做：

```bash
cd /Users/haogeng/Desktop/接单/240-图片生成模型
git diff -- system/frontend/src/views/GenerateView.vue system/frontend/src/views/BatchImageView.vue system/frontend/src/views/TitleWorkbenchView.vue system/backend/app/services/serializers.py
```

检查 API 缓存和 `channel_id` 返回是否仍符合需求。

如需人工验证前端，使用本地热重启服务：

```bash
cd /Users/haogeng/Desktop/接单/240-图片生成模型/system/frontend
npm run dev
```

然后在浏览器验证：

1. 生图页选择 API A。
2. 批量生图页选择 API B。
3. 返回生图页，确认仍是 API A。
4. 刷新批量生图页，确认仍是 API B。
5. 标题生成选择 API C 并刷新，确认仍是 API C。
6. 标题生成的 API C 不影响生图和批量生图。

如需真实验证重试：

1. 创建一个生图或批量生图任务。
2. 记录任务响应中的 `channel_id` 和 `model`。
3. 从作品记录点击重试。
4. 确认后端任务仍使用原 `tasks.channel_id` 和 `generations.model`。
5. 如果删除原 API 配置后重试，应失败并提示 API 配置不可用，不应切到默认 API。

## 下一个 agent 如何继续

1. 先运行 `git status --short`，确认工作区脏文件是否仍与本交接一致。
2. 不要回退用户已有改动；只在明确需要时修改目标文件。
3. 如果目标是继续完善 API 缓存，优先检查：
   - `system/frontend/src/views/GenerateView.vue`
   - `system/frontend/src/views/BatchImageView.vue`
   - `system/frontend/src/views/TitleWorkbenchView.vue`
   - `system/backend/app/services/serializers.py`
   - `system/backend/app/task_runner.py`
4. 如果目标是做报表/平均用时相关后续，优先检查：
   - `system/backend/app/controllers/admin_controller.py`
   - `system/frontend/src/views/DashboardView.vue`
   - `system/frontend/src/styles.css`
5. 如果要提交，先和用户确认是否包含 `system/backend/public` 构建产物。
6. 本地前端验证优先使用 `system/frontend` 热重启服务，不到部署阶段不要构建打包。
7. 最后至少重新执行：
   - `python -m compileall system/backend/app`
   - 如需前端人工验证：`cd /Users/haogeng/Desktop/接单/240-图片生成模型/system/frontend && npm run dev`
   - 只有部署或明确需要生产包验证时才执行：`npm run build`
