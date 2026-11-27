# clawhunt-2281-guest-consent

ClawHunt #2281 样品仓（任务编码 【S5-IP-005】): 会员空间平台 · 嘉宾授权登记与未授权录音的处理拦截。

录音进入 AI 处理前必须登记嘉宾授权：新增 ip_consents 表与接口
POST / GET / DELETE /api/ip/projects/{id}/consents，每位嘉宾一条，字段
guest_display_name、consent_doc_no（授权书编号）、scopes（voice 声音 /
portrait 肖像 / episode 节目 / clips 切片，多选）、valid_from、valid_until、
attachment_key（授权书扫描件存储键）、recorded_by。

## 规则

完整规则表见 data/consent_rules.md。摘要：

- 对谈与讲座至少 1 位嘉宾授权有效；现场版须 guest_names 中每位出镜嘉宾都有有效授权；现场版 guest_names 为空时处理直接拒绝。
- 登记授权时嘉宾必须在项目 guest_names 名单内，无关人员授权拒绝登记（400 guest_not_in_project）。
- 录音处理检查要求授权 scopes 非空且含 voice：空 scopes 或缺 voice 的授权不计为有效授权，处理返回 409。
- valid_until 早于当天的授权视为无效（有效期含当天）；consent_status 在每次读取/判定有效性时按当前日期（可注入今天）重算，自然过期后状态随即变为非 complete，不只依赖增删时快照。
- scopes 不含 clips 时禁止生成切片脚本；scopes 不含 episode 时禁止生成节目介绍。
- 不满足时 POST /api/ip/projects/{id}/process 返回 409，响应体列出缺失清单（哪位嘉宾缺哪项）。
- 新增、删除授权后自动重算项目 consent_status（missing / partial / complete）。
- 授权书扫描件只允许 PDF / JPG / PNG，≤ 10MB；声明大小与实际长度都须为整数（布尔值与浮点、字符串等非整数类型一律拒绝登记，400 attachment_size_type_invalid）；声明大小须与调用方同时传入的实际字节内容/长度一致，不一致拒绝登记（400 attachment_size_mismatch）。
- 实际字节缺失时仅执行声明大小检查，不验证真实文件头与实际存储字节数；生产以可信对象存储元数据为准。

## 文件

- src/consent.py：授权域规则（有效期、缺失清单、consent_status、范围门控），纯函数
- src/store.py：内存存储（每位嘉宾一条、嘉宾名单校验、附件校验、增删后自动重算状态、读取时按当前日期重算状态）
- src/api.py：接口层（POST / GET / DELETE consents、process、generate-clips、generate-intro），返回 (状态码, 响应体)
- src/fake_time.py：可注入“今天”（测试用，不依赖系统时钟）
- consent_config.yaml：范围、附件类型与大小上限、状态值
- data/consent_rules.md：规则表
- scripts/mutation_check.py：变异自证（17 个变异均须被对应检查抓住）
- tests/test_consent.py：测试套件（含 4 条平台验收标准）

## 运行与测试

```bash
bash setup.sh
```

一键自测分三步：1/3 pytest；2/3 变异自证；3/3 MANIFEST 核验。全部通过打印 `SELFTEST: PASS`。首次运行会自动建仓内 `.venv` 并安装 pytest。

也可直接跑：

```bash
python3 -m pytest -q tests/ # 测试套件（58 个测试）
python3 scripts/mutation_check.py # 变异自证（17 个变异均须被抓住）
```

## 验收标准对照

1. 现场版项目 3 位嘉宾只登记 2 位授权时触发处理返回 409，缺失清单列出第 3 位嘉宾：见 test_ac1_live_3_guests_2_consents_process_409_missing_third（缺失清单为 ["嘉宾丙"]）。
2. scopes 不含 clips 时调用切片生成被拒绝（有测试）：见 test_ac2_scopes_without_clips_clip_generation_refused（403 scope_not_granted）。
3. valid_until 为昨天的授权不计为有效（有测试）：见 test_ac3_valid_until_yesterday_not_valid（昨天到期的嘉宾列入缺失清单）；当天到期的授权仍有效，见 test_ac3_valid_until_today_is_valid。
4. consent_status 在新增、删除授权后按 3 个用例正确变化：见 test_ac4_status_three_cases_on_add_and_delete（新增第 1 位 missing→partial、补齐 partial→complete、删除 1 位 complete→partial）。

## 边界与接线点

- 样品用内存存储与可注入“今天”，未接真实数据库与真实文件存储；生产接线时把 Store 换成 SQLAlchemy 模型与 Alembic 迁移（ip_consents 表字段与本样品一致），把 attachment_key 换成真实对象存储键，接口形状不变，接线点是 Store 与 api 层。
- 附件校验只看扩展名、声明大小与调用方同时传入的实际字节内容/长度：样品不校验真实文件头，不校验对象存储里的实际字节数，不留存附件字节（只在登记时比对一次）；实际字节缺失时仅执行声明大小检查，不验证真实文件头与实际存储字节数；生产以可信对象存储元数据为准。生产使用可信对象存储元数据（存储侧返回的大小与内容哈希）再做一次校验，登记时以对象存储元数据为准。
- 全部数据均为虚构，不含真实个人信息、企业信息与客户名称。
