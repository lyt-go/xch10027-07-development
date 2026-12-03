# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              20个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/slip_domain.py  签条/材料共享判定
│   ├── app/services/base.py     共享服务骨架
│   ├── app/store.py          内存数据仓库与示例数据
│   └── tests/verify_sample_slip.py  底栖样本授权端到端验证
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数 |
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |
| 样本使用签条 | `sample_use_slip` | 样本使用签条 | 签条编号、航次编号、样本编号、持证单位 |
| 鉴定材料 | `identification_material` | 鉴定材料 | 材料编号、航次编号、样本编号、提交单位 |

## 底栖样本授权办理

协作单位登记参与航次后，协作样本本身没有可核对的鉴定使用权，需由船方签发
**样本使用签条** 授权：

- **签发签条**：航次须存在、持证单位须已登记参与该航次且协作有效；同一航次
  同一原样同一时刻只有一份有效签条。
- **送检与受理**：协作方（协作送检）或船方（船方接管）送交鉴定材料，服务端
  核验签条只适用于指定航次和指定原样——其他单位的同号样品登记即退回。
  受理后取得验收受理号；同一原样已有受理/验收材料时，第二份受理判冲突。
- **验收**：在底栖调查详情页执行「验收鉴定」，服务端再次核验签条与登记单位，
  把唯一一份已受理鉴定写入该记录的已确认材料（确认受理号、确认提交方）。
- **幂等**：断线重发的送检合并为同一条材料，重复受理返回原受理号，重复验收
  直接忽略；撤回材料/签条后受理位释放，同一原样仍只有一份鉴定可确认。
- **审计**：被撤回或移交的签条保留实际提交方、接手人和鉴定原件收取时间，
  提交记录全程可查；移交后协作人员与接手船方都能从原样继续办理。
- **终止**：协作单位可发起终止手续（在办期间既有签条与受理仍有效），办结后
  该单位持有的有效签条一律终止、在办材料退回。

端到端验证（先启动后端）：

```bash
cd backend
.venv/bin/python tests/verify_sample_slip.py
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
