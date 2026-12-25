# 前端内部组件库（`frontend/src/ui/`）

不引入 Element Plus / Naive UI 等第三方组件库，前端自己维护一套轻量组件库：**零运行时依赖、样式与设计系统同源、按业务需要演进**。本文说明它的边界、用法与维护约定。

## 1. 为什么自建而不是引组件库

- **风格统一**：整套界面是「暖色 · 朱砂/琥珀工作台」（见 `docs/design-system.md`），组件库的默认主题（蓝灰、圆角、阴影、字号）全部要覆盖，成本高于自己写；
- **体量**：本项目的通用控件只有按钮、下拉、分段、标签、弹窗、Toast 这几类，引入组件库会让前端产物从 ~140 KB 涨到 400 KB+；
- **构建环境**：生产服务器 2 核 2G 上跑 `docker compose build`，少一层依赖少一分风险；
- **可控**：每个组件的交互细节（键盘、无障碍、弹层层级、动效时长）都按本项目规范来，不用和第三方库的默认行为博弈。

如果以后确实需要日历、表格、虚拟列表这类复杂组件，再单独评估引入，并只引需要的那个包，不要整库引入。

## 2. 目录与样式归属

```
frontend/src/
├─ ui/                        # 内部组件库
│  ├─ tokens.css              # 设计变量（颜色 / 圆角 / 阴影 / 字体 / 缓动），main.js 全局引入
│  ├─ AppButton.vue           # 按钮
│  ├─ AppSelect.vue           # 下拉选择（自绘弹层）
│  ├─ AppSegmented.vue        # 分段选择
│  ├─ AppChipGroup.vue        # 标签选择
│  ├─ feedback.js             # 命令式反馈服务：confirmAction / promptAction / notify
│  └─ index.js                # 组件统一出口
├─ components/                # 业务组件（LoginView / SessionForm / ChatPanel / EvalCard / ReportDrawer …）
├─ style.css                  # 页面与布局样式（局部、一次性的结构）
├─ api.js                     # 接口封装
├─ main.js                    # 入口：tokens.css → style.css → App.vue
└─ App.vue                    # 登录态与整体布局
```

样式归属三原则：

| 样式类型 | 放在哪里 | 例子 |
|---|---|---|
| 设计变量 | `ui/tokens.css` | `--pen`、`--sheet`、`--radius`、`--shadow-menu` |
| 可复用控件的样式 | 组件自身的 `<style scoped>` | `.btn`、`.select-panel`、`.segment`、`.chip` |
| 页面结构与一次性布局 | `style.css`（全局） | `.app-shell`、`.form-row`、`.chat-header`、`.drawer-*` |

规则：**组件库里的样式用 `<style scoped>`**，不向全局泄漏；页面侧可以用外层类名微调位置（如 `class="new-session-btn"`、`class="btn-send"`），但不要在外层重写组件内部的颜色、圆角、字号。颜色、阴影一律引用 `var(--*)`，不要在组件里写死色值。

## 3. 设计变量（`ui/tokens.css`）

| 分组 | 变量 | 用途 |
|---|---|---|
| 表面 | `--desk` `--rail` `--sheet` `--sheet-2` `--tray` | 桌面 / 侧栏 / 纸面 / 次级纸面 / 托盘（分段控件底） |
| 文字 | `--ink` `--ink-2` `--muted` `--faint` | 主文字 / 次级 / 弱化 / 占位 |
| 线条 | `--rule` `--rule-strong` | 表格线、控件边框 |
| 主色 | `--pen` `--pen-strong` `--pen-wash` `--pen-line` | 朱砂橙：主按钮、聚焦、选中 |
| 判定 | `--pass*` `--warn*` `--fail*` | 通过 / 警告 / 失败（含 `-wash` 浅底、`-line` 浅线） |
| 印章 | `--seal` `--seal-fill` | 印章描边 / 危险按钮悬停底色 |
| 圆角 | `--radius-sm` `--radius` `--radius-lg` `--radius-pill` | 4 / 6 / 10 / 999px |
| 阴影 | `--shadow-sheet` `--shadow-pop` `--shadow-menu` `--shadow-raised` | 纸面 / 弹窗抽屉 / 下拉弹层 / 分段选中块 |
| 其他 | `--focus-ring` `--font-sans` `--font-mono` `--ease` | 聚焦光圈 / 字体 / 标准缓动 |

## 4. 组件说明

所有组件从 `../ui` 统一导入：

```js
import { AppButton, AppSelect, AppSegmented, AppChipGroup } from '../ui'
```

### AppButton

| Prop | 类型 | 默认 | 说明 |
|---|---|---|---|
| `variant` | `primary` \| `ghost` \| `danger` \| `danger-ghost` | `primary` | 主操作 / 线框次操作 / 实底危险 / 危险文字按钮 |
| `size` | `sm` \| `md` \| `lg` | `md` | 紧凑 / 默认 / 强调 |
| `block` | `Boolean` | `false` | 占满整行 |
| `tag` | `button` \| `a` | `button` | 链接按钮（如导出下载） |
| `type` | `String` | `button` | 仅 `tag="button"` 生效；表单提交须显式写 `type="submit"` |

默认 `type="button"` 是为了防止放在 `<form>` 里的普通按钮误触发提交；其余属性（`disabled`、`href`、`@click`、`class`）原样透传。

```vue
<AppButton type="submit" variant="primary" size="lg" :disabled="busy">开始面试</AppButton>
<AppButton variant="danger-ghost" @click="onFinish">结束面试</AppButton>
<AppButton tag="a" variant="ghost" :href="exportUrl" download>导出 Markdown</AppButton>
```

### AppSelect

下拉选择，替代原生 `<select>`。选项可以是字符串，或 `{ value, label, desc? }`（`desc` 显示为第二行小字说明）。

| Prop | 类型 | 默认 | 说明 |
|---|---|---|---|
| `v-model` | `String \| Number` | — | 当前值 |
| `options` | `Array` | 必填 | 字符串数组或 `{ value, label, desc }` 数组 |
| `placeholder` | `String` | `请选择` | 未选中时显示 |
| `disabled` | `Boolean` | `false` | 禁用 |
| `ariaLabel` | `String` | — | 无可见 `<label>` 时必填 |
| `@change` | — | — | 值变化时触发（`v-model` 之外的通知） |

行为：弹层 `Teleport` 到 `body`、fixed 定位（不会被弹窗/滚动容器裁切），空间不足自动向上翻开，宽度 240–420px 且不超出视口；键盘 ↑/↓/Home/End/Enter/Esc、首字母跳转、点击外部关闭；`role=combobox/listbox/option`。

```vue
<AppSelect v-model="role" :options="roleOptions" aria-label="应聘岗位" :disabled="busy" @change="..." />
```

### AppSegmented

2–4 个短选项的单选分段控件（级别、难度）。选项：字符串数组或 `{ value, label }`；Prop：`v-model`、`options`、`disabled`、`ariaLabel`。←/→/↑/↓ 切换并选中，Home/End 到首尾，语义 `radiogroup`。

### AppChipGroup

3–6 个选项的单选标签组（面试类型），可换行；API 与 AppSegmented 相同。选中为朱砂橙实底白字。

### feedback.js（配合 `DialogHost.vue` / `ToastHost.vue`）

命令式调用，页面不需要自己维护弹窗显隐：

```js
import { confirmAction, promptAction, notify } from '../ui/feedback'

const ok = await confirmAction({ title: '删除这条面试记录？', message: '…', confirmText: '删除', tone: 'danger' })
const result = await promptAction({ title: '重命名面试', fields: [{ name: 'title', label: '会话标题', value, required: true }] })
notify('已保存')
```

`DialogHost` / `ToastHost` 在 `App.vue` 根部挂载一次即可。

## 5. 何时抽成组件

满足任一条就抽到 `ui/`：

1. **复用 ≥ 2 处**，或预计会复用（按钮、下拉、分段）；
2. **带键盘 / 焦点 / 无障碍逻辑**（下拉、分段、标签选择）；
3. **带跨组件状态或命令式 API**（对话框、Toast）；
4. **需要统一配置入口**（变体、尺寸、危险态这类「配置管理」）。

只出现一次、只是排版结构的（如 `.form-row`、`.chat-header`、`.stepper`），留在 `style.css` 里用类名即可，不要为了「统一」把每个 `div` 都包成组件。

## 6. 新增 / 修改组件的步骤

1. 先查 `tokens.css`，缺变量就补到变量层，不要在组件里塞魔法色值；
2. 在 `ui/` 新建 `AppXxx.vue`：`<script setup>` + 语义化模板 + `<style scoped>`；
3. 交互类组件至少覆盖：Tab 焦点、Esc/方向键（如适用）、`disabled`、`aria-*`、减少动效（全局 `prefers-reduced-motion` 已统一处理）；
4. 在 `ui/index.js` 导出，并更新本文档的 API 表；
5. 把原使用处的内联实现/全局样式替换掉，删掉 `style.css` 里对应的旧规则；
6. 跑 `npm run build`，并用 mock 预览（见 `.preview-mock/`）截图检查桌面与 390px 移动端；
7. 在 `CHANGELOG.md` 的 `[Unreleased]` 记一笔。

## 7. 候选清单（暂未抽，按需再做）

- `AppModal`：弹窗壳（遮罩点击、Esc 关闭、焦点圈定、`aria-modal`），目前 `LlmSettingsModal` 自带壳、`DialogHost` 用 `dialog-*`；
- `AppInput` / `AppTextarea`：输入框目前是 `.field-input` 样式类，等出现「带前后缀 / 字数统计 / 错误态」的需求再封装；
- `AppStepper`：题目数量步进器，仅表单用一处。
