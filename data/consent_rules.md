# 授权规则表（S5-IP-005）

| 规则 | 值 | 说明 |
|---|---|---|
| 授权范围 scopes | voice / portrait / episode / clips，多选 | 声音 / 肖像 / 节目 / 切片 |
| 对谈 / 讲座处理前 | 至少 1 位嘉宾授权有效 | 否则处理返回 409 |
| 现场版处理前 | guest_names 中每位出镜嘉宾都有有效授权 | 否则处理返回 409，缺失清单列出缺授权的嘉宾 |
| 授权有效期 | valid_from ≤ 当天 ≤ valid_until | valid_until 早于当天视为无效 |
| scopes 不含 clips | 禁止生成切片脚本 | 调用返回 403 scope_not_granted |
| scopes 不含 episode | 禁止生成节目介绍 | 调用返回 403 scope_not_granted |
| 409 响应体 | 列出缺失清单 | 哪位嘉宾缺哪项（guest_display_name + missing） |
| consent_status | missing / partial / complete | 新增、删除授权后自动重算 |
| 授权书扫描件 | 只允许 PDF / JPG / PNG，≤ 10MB | 其他类型或超大返回 400 |
| 每位嘉宾一条授权 | 同一项目同一嘉宾重复登记返回 409 | 跨项目同名嘉宾互不影响 |

consent_status 口径：0 条有效授权为 missing；对谈 / 讲座有 ≥1 条有效授权为
complete；现场版全部出镜嘉宾都有有效授权为 complete，有一部分为 partial。
