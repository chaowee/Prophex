# 真实模型输出样本（重放夹具）

这一格放**模型真实回过的 JSON**，连同“这份输出该被怎么对待”的期望。重放用例
（`tests/test_provider_replay.py`）把它们喂给真实的 `PopValidatorService`，回答一个固定的问题：

> 本项目的校验与装配，吃不吃得下模型实际会写出来的形状？

样本让“模型真会那么写”从猜测变成一份可复跑的账。

## 文件格式

`*.json`，一份样本 = 一次回答：

```json
{
  "persona": "Technical",
  "source": "synthetic",
  "recorded_at": "2026-10-10T08:00:00+00:00",
  "model": "deepseek-flash",
  "finish_reason": "stop",
  "prompt_chars": 41230,
  "raw_output": "{\"persona\": \"Technical\", ...}",
  "expect": {
    "outcome": "accept",
    "degraded_reason_contains": []
  }
}
```

字段说明：

- `source`：`synthetic`（仓里自带的机制样本）或 `live`（真实模型）。
- `outcome`：`accept` 原样通过校验；`degrade` 被判降级。
- `degraded_reason_contains`：降级时必须命中的理由子串，逐条匹配。

两条硬约束：

- **不放 prompt、不放 key**。样本只记输出（`prompt_chars` 是字数）；提示词里带着用户自己的画布与设置。
- `expect` 记录的是**录制时的真实结论**。校验口径变化后用例变红，先确认新结论正确，再更新期望。

## 录制一份样本

```powershell
.runtime\python\windows-x64\venv\Scripts\python.exe -m pytest apps/gateway/tests/test_provider_replay.py -m live -k record -s
```

命令按角色逐个真调一次模型，把原始输出写成 `samples/<persona>-<时间>.json`；期望值由同一次运行的真实校验结论自动填入。样本是分发包之外的开发资料，录完请自行纳入外部版本副本。
