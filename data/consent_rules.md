# 授权规则表（S5-IP-005）

| 规则 | 值 | 说明 |
|---|---|---|
| 授权范围 scopes | voice / portrait / episode / clips，多选 | 声音 / 肖像 / 节目 / 切片 |
| 登记嘉宾名单校验 | 登记嘉宾必须在项目 guest_names 名单内 | 无关人员授权拒绝登记，返回 400 guest_not_in_project |
| 对谈 / 讲座处理前 | 至少 1 位嘉宾授权有效 | 否则处理返回 409 |
| 现场版处理前 | guest_names 中每位出镜嘉宾都有有效授权 | 否则处理返回 409，缺失清单列出缺授权的嘉宾 |
| 现场版空嘉宾名单 | guest_names 为空时处理直接拒绝 | 返回 409，缺失原因为 live_guest_list_empty |
| 录音处理范围要求 | 授权 scopes 非空且含 voice 才计为有效授权 | 空 scopes 或缺 voice 的授权不通过处理检查，返回 409 |
| 授权有效期 | valid_from ≤ 当天 ≤ valid_until | valid_until 早于当天视为无效 |
| scopes 不含 clips | 禁止生成切片脚本 | 调用返回 403 scope_not_granted |
| scopes 不含 episode | 禁止生成节目介绍 | 调用返回 403 scope_not_granted |
| 409 响应体 | 列出缺失清单 | 哪位嘉宾缺哪项（guest_display_name + missing） |
| consent_status | missing / partial / complete | 每次读取/判定有效性时按当前日期重算；新增、删除授权后也重算 |
| 授权书扫描件 | 只允许 PDF / JPG / PNG，≤ 10MB；声明大小与实际长度都须为整数，布尔值与非整数类型拒绝登记（400 attachment_size_type_invalid）；声明大小须与实际字节内容/长度一致 | 其他类型、超大、非法类型或声明与实际不一致返回 400；实际字节缺失时仅执行声明大小检查，不验证真实文件头与实际存储字节数；生产以可信对象存储元数据为准 |
| 每位嘉宾一条授权 | 同一项目同一嘉宾重复登记返回 409 | 跨项目同名嘉宾互不影响 |

consent_status 口径：0 条有效授权为 missing；对谈 / 讲座有 ≥1 条有效授权为
complete；现场版全部出镜嘉宾都有有效授权为 complete，有一部分为 partial。
“有效授权”指日期有效且 scopes 非空含 voice 的授权。consent_status 在每次
读取时按当前日期重算，自然过期后随即变为非 complete，不只依赖增删时快照。
